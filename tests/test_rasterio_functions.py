"""Tests for Rasterio functions."""
import pytest
import sys
import os
from pathlib import Path
import numpy as np
import rasterio
from rasterio.transform import from_bounds, from_origin
import geopandas as gpd
from shapely.geometry import Polygon

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
from gis_mcp.mcp import gis_mcp
from fastmcp import Client
import json
from tests.test_helpers import get_result_data


@pytest.fixture
def sample_raster_file(temp_dir):
    """Create a sample raster file for testing."""
    # Use pyproj to avoid PROJ database conflicts with PostgreSQL
    import pyproj
    data = np.random.randint(0, 255, (1, 10, 10), dtype=np.uint8)
    transform = from_bounds(0, 0, 10, 10, 10, 10)
    
    test_file = os.path.join(temp_dir, 'test_raster.tif')
    # Use pyproj to create CRS, then convert to WKT for rasterio
    # This avoids conflicts with PostgreSQL's PROJ database
    try:
        pyproj_crs = pyproj.CRS.from_epsg(4326)
        crs = pyproj_crs.to_wkt()
    except Exception:
        # Fallback to simple WKT string for EPSG:4326
        crs = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4326"]]'
    
    with rasterio.open(
        test_file,
        'w',
        driver='GTiff',
        height=10,
        width=10,
        count=1,
        dtype=data.dtype,
        crs=crs,
        transform=transform,
        nodata=0
    ) as dst:
        dst.write(data)
    
    return test_file


@pytest.fixture
def sample_vector_file(temp_dir):
    """Create a sample vector file for testing."""
    gdf = gpd.GeoDataFrame(
        {'id': [1, 2]},
        geometry=[
            Polygon([(2, 2), (4, 2), (4, 4), (2, 4), (2, 2)]),
            Polygon([(6, 6), (8, 6), (8, 8), (6, 8), (6, 6)])
        ],
        crs='EPSG:4326'
    )
    test_file = os.path.join(temp_dir, 'test_polygons.shp')
    gdf.to_file(test_file)
    return test_file


@pytest.fixture
def constant_raster_no_nodata(temp_dir):
    """10x10 raster of 100s with no nodata (issue #47 reproduction)."""
    test_file = os.path.join(temp_dir, "constant_100.tif")
    with rasterio.open(
        test_file,
        "w",
        driver="GTiff",
        width=10,
        height=10,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(0, 10, 1, 1),
    ) as dst:
        dst.write(np.full((1, 10, 10), 100, dtype=np.float32))
    return test_file


@pytest.fixture
def triangle_vector_file(temp_dir):
    """Triangle covering about half of a 0–10 / 0–10 bounding box."""
    gdf = gpd.GeoDataFrame(
        {"id": [1]},
        geometry=[Polygon([(0, 0), (10, 0), (0, 10), (0, 0)])],
        crs="EPSG:4326",
    )
    test_file = os.path.join(temp_dir, "triangle.geojson")
    gdf.to_file(test_file, driver="GeoJSON")
    return test_file


class TestBasicRasterOperations:
    """Test basic raster operations."""
    
    @pytest.mark.asyncio
    async def test_metadata_raster(self, sample_raster_file):
        """Test getting raster metadata."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("metadata_raster", {"path_or_url": sample_raster_file})
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert "metadata" in result_data
            metadata = result_data["metadata"]
            assert "width" in metadata
            assert "height" in metadata
            assert "count" in metadata
            assert metadata["width"] == 10
            assert metadata["height"] == 10
            assert metadata["georeferencing_source"] == "internal"
            assert metadata["georeferencing_conflict"] is False

    @pytest.mark.asyncio
    async def test_metadata_raster_detects_aux_xml_conflict(self, temp_dir):
        """Conflicting .aux.xml sidecar georeferencing is reported alongside internal metadata."""
        tif_path = os.path.join(temp_dir, "conflict.tif")
        with rasterio.open(
            tif_path,
            "w",
            driver="GTiff",
            height=10,
            width=10,
            count=1,
            dtype="uint8",
            crs="EPSG:4326",
            transform=from_bounds(0, 0, 10, 10, 10, 10),
        ) as dst:
            dst.write(np.ones((1, 10, 10), dtype="uint8"))

        with open(tif_path + ".aux.xml", "w") as f:
            f.write(
                "<PAMDataset>"
                "<SRS>EPSG:3857</SRS>"
                "<GeoTransform>100.0, 10.0, 0.0, 200.0, 0.0, -10.0</GeoTransform>"
                "</PAMDataset>"
            )

        async with Client(gis_mcp) as client:
            res = get_result_data(
                await client.call_tool("metadata_raster", {"path_or_url": tif_path})
            )
            assert res["status"] == "success"
            meta = res["metadata"]
            assert meta["crs"] == "EPSG:3857"
            assert meta["georeferencing_source"] == "sidecar_aux_xml"
            assert meta["georeferencing_conflict"] is True
            assert len(meta["sidecar_files"]) == 1
            assert meta["internal_georeferencing"]["crs"] == "EPSG:4326"
            assert meta["internal_georeferencing"]["bounds"] == [0.0, 0.0, 10.0, 10.0]
            assert "aux.xml" in res["message"].lower()

    @pytest.mark.asyncio
    async def test_metadata_raster_ignores_non_conflicting_aux_xml(self, temp_dir):
        """Stats-only .aux.xml sidecar does not flag a georeferencing conflict."""
        tif_path = os.path.join(temp_dir, "stats_only.tif")
        with rasterio.open(
            tif_path,
            "w",
            driver="GTiff",
            height=10,
            width=10,
            count=1,
            dtype="uint8",
            crs="EPSG:4326",
            transform=from_bounds(0, 0, 10, 10, 10, 10),
        ) as dst:
            dst.write(np.ones((1, 10, 10), dtype="uint8"))

        with open(tif_path + ".aux.xml", "w") as f:
            f.write(
                '<PAMDataset><PAMRasterBand band="1"><Metadata>'
                '<MDI key="STATISTICS_MINIMUM">1</MDI>'
                "</Metadata></PAMRasterBand></PAMDataset>"
            )

        async with Client(gis_mcp) as client:
            res = get_result_data(
                await client.call_tool("metadata_raster", {"path_or_url": tif_path})
            )
            assert res["status"] == "success"
            meta = res["metadata"]
            assert meta["georeferencing_source"] == "internal"
            assert meta["georeferencing_conflict"] is False
            assert "internal_georeferencing" not in meta
    
    @pytest.mark.asyncio
    async def test_get_raster_crs(self, sample_raster_file):
        """Test getting raster CRS."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("get_raster_crs", {"path_or_url": sample_raster_file})
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert "wkt" in result_data
            assert "proj4" in result_data
    
    @pytest.mark.asyncio
    async def test_extract_band(self, sample_raster_file, temp_dir):
        """Test extracting a band."""
        output_path = os.path.join(temp_dir, "band.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("extract_band", {
                "source": sample_raster_file,
                "band_index": 1,
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_raster_band_statistics(self, sample_raster_file):
        """Test calculating band statistics."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("raster_band_statistics", {
                "source": sample_raster_file
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert "statistics" in result_data
            # Statistics are nested by band name (e.g., "Band 1")
            band_stats = list(result_data["statistics"].values())[0]
            assert "min" in band_stats
            assert "max" in band_stats
            assert "mean" in band_stats
    
    @pytest.mark.asyncio
    async def test_raster_histogram(self, sample_raster_file):
        """Test computing raster histogram."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("raster_histogram", {
                "source": sample_raster_file
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert "histograms" in result_data


class TestRasterProcessing:
    """Test raster processing operations."""
    
    @pytest.mark.asyncio
    async def test_clip_raster_with_shapefile(self, sample_raster_file, sample_vector_file, temp_dir):
        """Test clipping raster with shapefile."""
        output_path = os.path.join(temp_dir, "clipped_raster.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("clip_raster_with_shapefile", {
                "raster_path_or_url": sample_raster_file,
                "shapefile_path": sample_vector_file,
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_resample_raster(self, sample_raster_file, temp_dir):
        """Test resampling raster."""
        output_path = os.path.join(temp_dir, "resampled.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("resample_raster", {
                "source": sample_raster_file,
                "scale_factor": 0.5,
                "resampling": "bilinear",
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_reproject_raster(self, sample_raster_file, temp_dir):
        """Test reprojecting raster."""
        output_path = os.path.join(temp_dir, "reprojected.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("reproject_raster", {
                "source": sample_raster_file,
                "target_crs": "EPSG:3857",
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
            with rasterio.open(output_path) as out:
                assert out.crs.to_epsg() == 3857

    @pytest.mark.asyncio
    async def test_reproject_raster_preserves_epsg_authority(self, temp_dir):
        """Proj4 output CRS drops authority codes such as EPSG:3414 (issue #48)."""
        src = os.path.join(temp_dir, "src_4326.tif")
        with rasterio.open(
            src,
            "w",
            driver="GTiff",
            width=10,
            height=10,
            count=1,
            dtype="float32",
            crs="EPSG:4326",
            transform=from_origin(103.6, 1.47, 0.004, 0.002),
        ) as src_ds:
            src_ds.write(np.ones((1, 10, 10), dtype="float32"))

        async with Client(gis_mcp) as client:
            for code in (3414, 32648, 3857):
                dst = os.path.join(temp_dir, f"dst_{code}.tif")
                result = await client.call_tool("reproject_raster", {
                    "source": src,
                    "target_crs": f"EPSG:{code}",
                    "destination": dst,
                })
                result_data = get_result_data(result)
                assert result_data["status"] == "success"
                with rasterio.open(dst) as out:
                    assert out.crs.to_epsg() == code
    
    @pytest.mark.asyncio
    async def test_tile_raster(self, sample_raster_file, temp_dir):
        """Test tiling raster."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("tile_raster", {
                "source": sample_raster_file,
                "tile_size": 5,
                "destination_dir": temp_dir
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert "tiles_created" in result_data


class TestRasterAnalysis:
    """Test raster analysis operations."""
    
    @pytest.mark.asyncio
    async def test_compute_ndvi(self, temp_dir):
        """Test computing NDVI."""
        # Create a simple 2-band raster (red and NIR)
        data = np.random.randint(0, 255, (2, 10, 10), dtype=np.uint8)
        transform = from_bounds(0, 0, 10, 10, 10, 10)
        
        # Use pyproj to avoid PROJ database conflicts with PostgreSQL
        import pyproj
        try:
            pyproj_crs = pyproj.CRS.from_epsg(4326)
            crs = pyproj_crs.to_wkt()
        except Exception:
            # Fallback to simple WKT string for EPSG:4326
            crs = 'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4326"]]'
        
        raster_file = os.path.join(temp_dir, 'multiband.tif')
        with rasterio.open(
            raster_file,
            'w',
            driver='GTiff',
            height=10,
            width=10,
            count=2,
            dtype=data.dtype,
            crs=crs,
            transform=transform
        ) as dst:
            dst.write(data)
        
        output_path = os.path.join(temp_dir, "ndvi.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("compute_ndvi", {
                "source": raster_file,
                "red_band_index": 1,
                "nir_band_index": 2,
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)

    @pytest.mark.asyncio
    async def test_compute_ndvi_applies_scales_offsets_and_nodata(self, temp_dir):
        """Sentinel-2 PB 04.00 scales/offsets and nodata=0 must not corrupt NDVI or 0.0 pixels."""
        src_path = os.path.join(temp_dir, "s2_pb0400.tif")
        # Pixel (0,0): nodata=0
        # Pixel (0,1): red=1500 (refl 0.05), nir=3000 (refl 0.20) -> NDVI = 0.60
        # Pixel (1,0): red=2000 (refl 0.10), nir=2000 (refl 0.10) -> NDVI = 0.00
        # Pixel (1,1): red=1500 (refl 0.05), nir=3000 (refl 0.20) -> NDVI = 0.60
        data = np.array(
            [
                [[0, 1500], [2000, 1500]],
                [[0, 3000], [2000, 3000]],
            ],
            dtype=np.uint16,
        )
        with rasterio.open(
            src_path,
            "w",
            driver="GTiff",
            height=2,
            width=2,
            count=2,
            dtype="uint16",
            crs="EPSG:4326",
            transform=from_bounds(0, 0, 2, 2, 2, 2),
            nodata=0,
        ) as dst:
            dst.write(data)
            dst.scales = (0.0001, 0.0001)
            dst.offsets = (-0.1, -0.1)

        ndvi_path = os.path.join(temp_dir, "s2_ndvi.tif")
        async with Client(gis_mcp) as client:
            res = get_result_data(
                await client.call_tool(
                    "compute_ndvi",
                    {
                        "source": src_path,
                        "red_band_index": 1,
                        "nir_band_index": 2,
                        "destination": ndvi_path,
                    },
                )
            )
            assert res["status"] == "success"

            with rasterio.open(ndvi_path) as out:
                assert out.nodata == -9999.0
                arr = out.read(1)
                assert arr[0, 0] == -9999.0
                assert arr[0, 1] == pytest.approx(0.6, abs=1e-5)
                assert arr[1, 0] == pytest.approx(0.0, abs=1e-5)
                assert arr[1, 1] == pytest.approx(0.6, abs=1e-5)

            meta_res = get_result_data(
                await client.call_tool("metadata_raster", {"path_or_url": ndvi_path})
            )
            assert meta_res["status"] == "success"
            json.dumps(meta_res, allow_nan=False)

            stats_res = get_result_data(
                await client.call_tool("raster_band_statistics", {"source": ndvi_path})
            )
            assert stats_res["status"] == "success"
            band_stats = stats_res["statistics"]["Band 1"]
            assert band_stats["min"] == pytest.approx(0.0, abs=1e-5)
            assert band_stats["max"] == pytest.approx(0.6, abs=1e-5)
            assert band_stats["mean"] == pytest.approx(0.4, abs=1e-5)

            with pytest.raises(Exception):
                await client.call_tool(
                    "compute_ndvi",
                    {
                        "source": src_path,
                        "red_band_index": 99,
                        "nir_band_index": 2,
                        "destination": ndvi_path,
                    },
                )
    
    @pytest.mark.asyncio
    async def test_raster_algebra(self, sample_raster_file, temp_dir):
        """Test raster algebra."""
        output_path = os.path.join(temp_dir, "algebra.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("raster_algebra", {
                "raster1": sample_raster_file,
                "raster2": sample_raster_file,
                "band_index": 1,
                "operation": "add",
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_concat_bands(self, sample_raster_file, temp_dir):
        """Test concatenating bands."""
        # Create a folder with two raster files for concat_bands
        import shutil
        concat_dir = os.path.join(temp_dir, "concat_input")
        os.makedirs(concat_dir, exist_ok=True)
        shutil.copy(sample_raster_file, os.path.join(concat_dir, "band1.tif"))
        shutil.copy(sample_raster_file, os.path.join(concat_dir, "band2.tif"))
        
        output_path = os.path.join(temp_dir, "concat.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("concat_bands", {
                "folder_path": concat_dir,
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_weighted_band_sum(self, sample_raster_file, temp_dir):
        """Test weighted band sum."""
        output_path = os.path.join(temp_dir, "weighted.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("weighted_band_sum", {
                "source": sample_raster_file,
                "weights": [1.0],
                "destination": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)


class TestAdvancedAnalysis:
    """Test advanced analysis operations."""
    
    @pytest.mark.asyncio
    async def test_zonal_statistics(self, sample_raster_file, sample_vector_file):
        """Test zonal statistics."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("zonal_statistics", {
                "raster_path": sample_raster_file,
                "vector_path": sample_vector_file,
                "stats": ["mean", "min", "max"]
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert "results" in result_data
            assert len(result_data["results"]) > 0

    @pytest.mark.asyncio
    async def test_zonal_statistics_ignores_fill_when_no_nodata(
        self, constant_raster_no_nodata, triangle_vector_file
    ):
        """Fill pixels outside the polygon must not be counted as 0 (issue #47)."""
        async with Client(gis_mcp) as client:
            result = await client.call_tool("zonal_statistics", {
                "raster_path": constant_raster_no_nodata,
                "vector_path": triangle_vector_file,
                "stats": ["mean", "min", "max", "count"],
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            stats = result_data["results"][0]
            assert stats["mean"] == 100.0
            assert stats["min"] == 100.0
            assert stats["max"] == 100.0
            assert stats["count"] > 0
            # Cropped bbox is 10x10; the triangle covers about half, not the fill zeros.
            assert stats["count"] < 100

    @pytest.mark.asyncio
    async def test_clip_raster_writes_nodata_when_source_has_none(
        self, constant_raster_no_nodata, triangle_vector_file, temp_dir
    ):
        """Clipped output must set nodata so outside-polygon pixels are not 0."""
        output_path = os.path.join(temp_dir, "clipped_no_nodata.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("clip_raster_with_shapefile", {
                "raster_path_or_url": constant_raster_no_nodata,
                "shapefile_path": triangle_vector_file,
                "destination": output_path,
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"

        with rasterio.open(output_path) as src:
            assert src.nodata is not None
            band = src.read(1, masked=True)
            assert np.ma.is_masked(band)
            assert float(band.mean()) == 100.0
            assert float(band.min()) == 100.0
            assert float(band.max()) == 100.0
    
    @pytest.mark.asyncio
    async def test_reclassify_raster(self, sample_raster_file, temp_dir):
        """Test reclassifying raster."""
        output_path = os.path.join(temp_dir, "reclassified.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("reclassify_raster", {
                "raster_path": sample_raster_file,
                "reclass_map": {0: 1, 255: 2},
                "output_path": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_focal_statistics(self, sample_raster_file, temp_dir):
        """Test focal statistics."""
        output_path = os.path.join(temp_dir, "focal.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("focal_statistics", {
                "raster_path": sample_raster_file,
                "statistic": "mean",
                "size": 3,
                "output_path": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_hillshade(self, sample_raster_file, temp_dir):
        """Test hillshade generation."""
        output_path = os.path.join(temp_dir, "hillshade.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("hillshade", {
                "raster_path": sample_raster_file,
                "azimuth": 315,
                "angle_altitude": 45,
                "output_path": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
    
    @pytest.mark.asyncio
    async def test_write_raster(self, sample_raster_file, temp_dir):
        """Test writing raster from array."""
        # Read existing raster to get reference
        with rasterio.open(sample_raster_file) as src:
            data = src.read(1)
        
        output_path = os.path.join(temp_dir, "written.tif")
        async with Client(gis_mcp) as client:
            result = await client.call_tool("write_raster", {
                "array": data.tolist(),
                "reference_raster": sample_raster_file,
                "output_path": output_path
            })
            result_data = get_result_data(result)
            assert result_data["status"] == "success"
            assert os.path.exists(output_path)
