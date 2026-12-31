"""Tests for GIS-MCP 0.18.0 Priority 1 algorithms."""

from __future__ import annotations

import os
from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import LineString, Point, Polygon
from fastmcp import Client

from gis_mcp.mcp import gis_mcp
from gis_mcp.tool_groups import GROUPS, apply_module_filter, enabled_tool_names
from tests.test_helpers import get_result_data

_WGS84_WKT = (
    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,'
    'AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,'
    'AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,'
    'AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4326"]]'
)
_UTM_WKT = (
    'PROJCS["WGS 84 / UTM zone 32N",GEOGCS["WGS 84",DATUM["WGS_1984",'
    'SPHEROID["WGS 84",6378137,298.257223563]],PRIMEM["Greenwich",0],'
    'UNIT["degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],'
    'PARAMETER["latitude_of_origin",0],PARAMETER["central_meridian",9],'
    'PARAMETER["scale_factor",0.9996],PARAMETER["false_easting",500000],'
    'PARAMETER["false_northing",0],UNIT["metre",1]]'
)


def _write_raster(path, data, transform, crs=_UTM_WKT, nodata=-9999.0, dtype=None):
    array = np.asarray(data)
    if array.ndim == 2:
        array = array[np.newaxis, ...]
    profile = {
        "driver": "GTiff",
        "height": array.shape[1],
        "width": array.shape[2],
        "count": array.shape[0],
        "dtype": dtype or str(array.dtype),
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(array.astype(profile["dtype"]))
    return path


@pytest.fixture
def point_layer(temp_dir):
    gdf = gpd.GeoDataFrame(
        {"id": [1, 2, 3, 4], "value": [10.0, 20.0, 30.0, 40.0]},
        geometry=[Point(0, 0), Point(10, 0), Point(0, 10), Point(10, 10)],
        crs=_UTM_WKT,
    )
    path = os.path.join(temp_dir, "points.gpkg")
    gdf.to_file(path, driver="GPKG")
    return path


@pytest.fixture
def split_layers(temp_dir):
    polygons = gpd.GeoDataFrame(
        {"name": ["parcel"]},
        geometry=[Polygon([(0, 0), (10, 0), (10, 10), (0, 10)])],
        crs=_UTM_WKT,
    )
    lines = gpd.GeoDataFrame(
        {"id": [1]},
        geometry=[LineString([(5, -1), (5, 11)])],
        crs=_UTM_WKT,
    )
    poly_path = os.path.join(temp_dir, "parcels.gpkg")
    line_path = os.path.join(temp_dir, "split_line.gpkg")
    polygons.to_file(poly_path, driver="GPKG")
    lines.to_file(line_path, driver="GPKG")
    return poly_path, line_path


@pytest.fixture
def dem_raster(temp_dir):
    data = np.array(
        [
            [10, 12, 14, 16, 18],
            [11, 20, 22, 24, 19],
            [12, 21, 40, 25, 20],
            [13, 22, 24, 26, 21],
            [14, 16, 18, 20, 22],
        ],
        dtype="float32",
    )
    path = os.path.join(temp_dir, "dem.tif")
    transform = from_origin(500000, 4500000, 10, 10)
    return _write_raster(path, data, transform, nodata=-9999.0)


@pytest.fixture
def two_rasters(temp_dir):
    left = np.arange(16, dtype="float32").reshape(4, 4)
    right = np.ones((4, 4), dtype="float32") * 2
    left_path = os.path.join(temp_dir, "left.tif")
    right_path = os.path.join(temp_dir, "right.tif")
    _write_raster(left_path, left, from_origin(0, 4, 1, 1), nodata=-9999)
    _write_raster(right_path, right, from_origin(2, 4, 1, 1), nodata=-9999)
    return left_path, right_path


class TestVectorSplit:
    @pytest.mark.asyncio
    async def test_split_polygon_by_line(self, split_layers, temp_dir):
        poly_path, line_path = split_layers
        output = os.path.join(temp_dir, "split.gpkg")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "split_vector",
                {"gdf_path": poly_path, "splitter_path": line_path, "output_path": output},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        assert data["num_features"] == 2
        assert os.path.exists(output)
        out = gpd.read_file(output)
        assert set(out["name"]) == {"parcel"}
        assert pytest.approx(out.area.sum(), rel=1e-6) == 100.0

    @pytest.mark.asyncio
    async def test_split_empty_input(self, temp_dir, split_layers):
        _, line_path = split_layers
        empty = gpd.GeoDataFrame({"name": []}, geometry=[], crs=_UTM_WKT)
        empty_path = os.path.join(temp_dir, "empty.gpkg")
        empty.to_file(empty_path, driver="GPKG")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "split_vector",
                {"gdf_path": empty_path, "splitter_path": line_path},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        assert data["num_features"] == 0
        assert data["empty"] is True

    @pytest.mark.asyncio
    async def test_split_crs_mismatch_is_aligned(self, split_layers, temp_dir):
        poly_path, _ = split_layers
        lines = gpd.GeoDataFrame(
            {"id": [1]},
            geometry=[LineString([(5, -1), (5, 11)])],
            crs=_UTM_WKT,
        ).to_crs(_WGS84_WKT)
        line_path = os.path.join(temp_dir, "split_line_4326.gpkg")
        lines.to_file(line_path, driver="GPKG")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "split_vector",
                {"gdf_path": poly_path, "splitter_path": line_path},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        assert data["num_features"] >= 1


class TestRasterPriority1:
    @pytest.mark.asyncio
    async def test_mosaic_first(self, two_rasters, temp_dir):
        left, right = two_rasters
        output = os.path.join(temp_dir, "mosaic.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "mosaic_rasters",
                {"raster_paths": [left, right], "output_path": output, "method": "first"},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(output) as src:
            mosaic = src.read(1)
            assert src.width == 6
            assert mosaic[0, 0] == 0
            assert mosaic[0, 5] == 2

    @pytest.mark.asyncio
    async def test_raster_calculator_ndvi_like(self, temp_dir):
        red = np.array([[1, 2], [3, 4]], dtype="float32")
        nir = np.array([[2, 4], [6, 8]], dtype="float32")
        red_path = os.path.join(temp_dir, "red.tif")
        nir_path = os.path.join(temp_dir, "nir.tif")
        out_path = os.path.join(temp_dir, "ndvi.tif")
        transform = from_origin(0, 2, 1, 1)
        _write_raster(red_path, red, transform)
        _write_raster(nir_path, nir, transform)
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "raster_calculator",
                {
                    "expression": "(nir-red)/(nir+red)",
                    "rasters": {"nir": nir_path, "red": red_path},
                    "output_path": out_path,
                },
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out_path) as src:
            ndvi = src.read(1)
            expected = (nir - red) / (nir + red)
            np.testing.assert_allclose(ndvi, expected, rtol=1e-5)

    @pytest.mark.asyncio
    async def test_raster_calculator_rejects_unsafe_expression(self, temp_dir):
        red = np.ones((2, 2), dtype="float32")
        path = os.path.join(temp_dir, "red.tif")
        _write_raster(path, red, from_origin(0, 2, 1, 1))
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "raster_calculator",
                {
                    "expression": "__import__('os').system('echo hi')",
                    "rasters": {"red": path},
                    "output_path": os.path.join(temp_dir, "bad.tif"),
                },
            )
        data = get_result_data(result)
        assert data["status"] == "error"

    @pytest.mark.asyncio
    async def test_reclassify_ranges_and_nodata(self, temp_dir):
        data = np.array([[1, 5, -9999], [8, 12, 3]], dtype="float32")
        path = os.path.join(temp_dir, "classes.tif")
        out = os.path.join(temp_dir, "reclass.tif")
        _write_raster(path, data, from_origin(0, 2, 1, 1), nodata=-9999)
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "reclassify_raster",
                {
                    "raster_path": path,
                    "reclass_map": {"1-6": 1, "7-12": 2},
                    "output_path": out,
                },
            )
        payload = get_result_data(result)
        assert payload["status"] == "success"
        with rasterio.open(out) as src:
            reclassed = src.read(1)
            assert reclassed[0, 0] == 1
            assert reclassed[1, 1] == 2
            assert reclassed[0, 2] == -9999


class TestTerrain:
    @pytest.mark.asyncio
    async def test_slope_on_plane(self, temp_dir):
        cols = np.arange(6, dtype="float32")
        dem = np.tile(cols * 10.0, (6, 1))
        path = os.path.join(temp_dir, "plane.tif")
        out = os.path.join(temp_dir, "slope.tif")
        _write_raster(path, dem, from_origin(500000, 4500000, 10, 10))
        async with Client(gis_mcp) as client:
            result = await client.call_tool("slope", {"raster_path": path, "output_path": out})
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out) as src:
            slope = src.read(1)
            interior = slope[1:-1, 1:-1]
            expected = np.degrees(np.arctan(1.0))
            np.testing.assert_allclose(interior, expected, atol=0.5)

    @pytest.mark.asyncio
    async def test_aspect_east_facing_plane(self, temp_dir):
        cols = np.arange(6, dtype="float32")
        dem = np.tile(cols * 10.0, (6, 1))
        path = os.path.join(temp_dir, "plane.tif")
        out = os.path.join(temp_dir, "aspect.tif")
        _write_raster(path, dem, from_origin(500000, 4500000, 10, 10))
        async with Client(gis_mcp) as client:
            result = await client.call_tool("aspect", {"raster_path": path, "output_path": out})
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out) as src:
            aspect = src.read(1)
            interior = aspect[2, 2]
            assert 250 <= interior <= 290 or 70 <= interior <= 110

    @pytest.mark.asyncio
    async def test_tri_flat_surface_is_zero(self, temp_dir):
        dem = np.ones((5, 5), dtype="float32") * 15
        path = os.path.join(temp_dir, "flat.tif")
        out = os.path.join(temp_dir, "tri.tif")
        _write_raster(path, dem, from_origin(500000, 4500000, 10, 10))
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "terrain_ruggedness_index",
                {"raster_path": path, "output_path": out},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out) as src:
            tri = src.read(1)
            np.testing.assert_allclose(tri, 0, atol=1e-5)

    @pytest.mark.asyncio
    async def test_tpi_peak_is_positive(self, dem_raster, temp_dir):
        out = os.path.join(temp_dir, "tpi.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "topographic_position_index",
                {"raster_path": dem_raster, "output_path": out, "size": 3},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out) as src:
            tpi = src.read(1)
            assert tpi[2, 2] > 0

    @pytest.mark.asyncio
    async def test_contours_and_save(self, dem_raster, temp_dir):
        out = os.path.join(temp_dir, "contours.gpkg")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "contour_lines",
                {"raster_path": dem_raster, "output_path": out, "interval": 10},
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        assert data["num_features"] >= 1
        assert os.path.exists(out)

    @pytest.mark.asyncio
    async def test_viewshed_observer_visible(self, dem_raster, temp_dir):
        out = os.path.join(temp_dir, "viewshed.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "viewshed",
                {
                    "raster_path": dem_raster,
                    "observer_x": 500025,
                    "observer_y": 4499975,
                    "output_path": out,
                    "observer_height": 2.0,
                },
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out) as src:
            vis = src.read(1)
            assert vis[2, 2] == 1
            assert data["visible_cells"] >= 1

    @pytest.mark.asyncio
    async def test_geographic_slope_uses_meters(self, temp_dir):
        dem = np.tile(np.arange(5, dtype="float32"), (5, 1))
        path = os.path.join(temp_dir, "geo_dem.tif")
        out = os.path.join(temp_dir, "geo_slope.tif")
        _write_raster(path, dem, from_origin(9.0, 45.0, 0.001, 0.001), crs=_WGS84_WKT)
        async with Client(gis_mcp) as client:
            result = await client.call_tool("slope", {"raster_path": path, "output_path": out})
        data = get_result_data(result)
        assert data["status"] == "success"
        assert data["geographic_crs"] is True
        dx, dy = data["cell_size_meters"]
        assert dx > 1
        assert dy > 1


class TestGeostatistics:
    @pytest.mark.asyncio
    async def test_idw_recovers_sample_neighborhood(self, point_layer, temp_dir):
        out = os.path.join(temp_dir, "idw.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "interpolate_idw",
                {
                    "points_path": point_layer,
                    "value_field": "value",
                    "output_path": out,
                    "resolution": 2.0,
                    "power": 2.0,
                },
            )
        data = get_result_data(result)
        assert data["status"] == "success"
        with rasterio.open(out) as src:
            grid = src.read(1)
            assert src.crs is not None
            assert np.nanmin(grid) >= 9
            assert np.nanmax(grid) <= 41

    @pytest.mark.asyncio
    async def test_idw_invalid_field(self, point_layer, temp_dir):
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "interpolate_idw",
                {
                    "points_path": point_layer,
                    "value_field": "missing",
                    "output_path": os.path.join(temp_dir, "bad.tif"),
                },
            )
        data = get_result_data(result)
        assert data["status"] == "error"

    @pytest.mark.asyncio
    async def test_spline_and_variogram(self, point_layer, temp_dir):
        out = os.path.join(temp_dir, "spline.tif")
        async with Client(gis_mcp) as client:
            spline = await client.call_tool(
                "interpolate_spline",
                {
                    "points_path": point_layer,
                    "value_field": "value",
                    "output_path": out,
                    "width": 8,
                    "height": 8,
                },
            )
            variogram = await client.call_tool(
                "variogram_analysis",
                {"points_path": point_layer, "value_field": "value", "n_lags": 4},
            )
        spline_data = get_result_data(spline)
        vario_data = get_result_data(variogram)
        assert spline_data["status"] == "success"
        assert vario_data["status"] == "success"
        assert vario_data["fitted"]["range"] > 0
        assert os.path.exists(out)

    @pytest.mark.asyncio
    async def test_ordinary_and_universal_kriging(self, point_layer, temp_dir):
        pytest.importorskip("pykrige")
        ok_path = os.path.join(temp_dir, "ok.tif")
        uk_path = os.path.join(temp_dir, "uk.tif")
        async with Client(gis_mcp) as client:
            ordinary = await client.call_tool(
                "interpolate_kriging",
                {
                    "points_path": point_layer,
                    "value_field": "value",
                    "output_path": ok_path,
                    "method": "ordinary",
                    "width": 6,
                    "height": 6,
                },
            )
            universal = await client.call_tool(
                "interpolate_kriging",
                {
                    "points_path": point_layer,
                    "value_field": "value",
                    "output_path": uk_path,
                    "method": "universal",
                    "width": 6,
                    "height": 6,
                },
            )
        ok = get_result_data(ordinary)
        uk = get_result_data(universal)
        assert ok["status"] == "success"
        assert uk["status"] == "success"
        assert os.path.exists(ok["variance_path"])
        with rasterio.open(ok_path) as src:
            assert src.read(1).shape == (6, 6)

    @pytest.mark.asyncio
    async def test_kriging_missing_dependency_message(self, point_layer, temp_dir, monkeypatch):
        import gis_mcp.geostatistics_functions as geostats
        from gis_mcp.analysis_common import missing_dependency_error

        def _boom(module_name, extra, package=None):
            if module_name == "pykrige":
                raise missing_dependency_error("pykrige", extra)
            return __import__(module_name)

        monkeypatch.setattr(geostats, "require_module", _boom)
        async with Client(gis_mcp) as client:
            result = await client.call_tool(
                "interpolate_kriging",
                {
                    "points_path": point_layer,
                    "value_field": "value",
                    "output_path": os.path.join(temp_dir, "krige_missing.tif"),
                },
            )
        data = get_result_data(result)
        assert data["status"] == "error"
        assert "gis-mcp[geostatistics]" in data["message"]


class TestRegistration:
    def test_new_tools_are_registered_and_grouped(self):
        names = set(gis_mcp._tool_manager._tools)
        expected = {
            "split_vector",
            "mosaic_rasters",
            "raster_calculator",
            "slope",
            "aspect",
            "contour_lines",
            "viewshed",
            "terrain_ruggedness_index",
            "topographic_position_index",
            "interpolate_idw",
            "interpolate_spline",
            "interpolate_kriging",
            "variogram_analysis",
        }
        assert expected.issubset(names)
        assert "split_vector" in GROUPS["vector"]
        assert "mosaic_rasters" in GROUPS["raster"]
        assert "slope" in GROUPS["terrain"]
        assert "interpolate_idw" in GROUPS["geostatistics"]
        duplicates = [name for name in names if list(gis_mcp._tool_manager._tools).count(name) > 1]
        assert duplicates == []

    def test_module_filter_terrain_and_geostatistics(self):
        previous_include = gis_mcp.include_tags
        previous_exclude = gis_mcp.exclude_tags
        try:
            apply_module_filter(gis_mcp, modules="terrain", exclude="")
            names = set(enabled_tool_names(gis_mcp))
            assert "slope" in names
            assert "hillshade" in names
            assert "buffer" not in names
            apply_module_filter(gis_mcp, modules="geostatistics", exclude="")
            names = set(enabled_tool_names(gis_mcp))
            assert "interpolate_idw" in names
            assert "slope" not in names
        finally:
            gis_mcp.include_tags = previous_include
            gis_mcp.exclude_tags = previous_exclude

    @pytest.mark.asyncio
    async def test_save_results_can_persist_new_tool_output(self, dem_raster, temp_dir):
        slope_path = os.path.join(temp_dir, "slope_save.tif")
        async with Client(gis_mcp) as client:
            slope = await client.call_tool(
                "slope",
                {"raster_path": dem_raster, "output_path": slope_path},
            )
            slope_data = get_result_data(slope)
            saved = await client.call_tool(
                "save_results",
                {
                    "data": slope_data,
                    "filename": "slope_meta",
                    "formats": ["json"],
                    "folder": temp_dir,
                },
            )
        saved_data = get_result_data(saved)
        assert slope_data["status"] == "success"
        assert saved_data["status"] == "success"
        assert os.path.exists(saved_data["saved_files"]["json"])

    def test_existing_overlay_still_covers_erase_union_identity(self):
        overlay = gis_mcp._tool_manager._tools["overlay_gpd"]
        text = (overlay.description or "").lower()
        assert "difference" in text
        assert "union" in text
        assert "identity" in text
        assert "erase_vector" not in gis_mcp._tool_manager._tools
        assert "union_vector" not in gis_mcp._tool_manager._tools
