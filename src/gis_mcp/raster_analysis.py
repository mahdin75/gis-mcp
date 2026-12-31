"""Priority 1 raster analysis tools that extend the existing Rasterio catalog."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from .analysis_common import (
    open_raster,
    raster_success,
    resolve_output_path,
    safe_eval_raster,
)
from .mcp import gis_mcp

logger = logging.getLogger(__name__)


@gis_mcp.resource("gis://raster/analysis")
def get_raster_analysis_operations() -> Dict[str, Any]:
    """List Priority 1 raster analysis operations."""
    return {
        "operations": ["mosaic_rasters", "raster_calculator"],
        "already_available": {
            "reclassify": "reclassify_raster",
            "resample": "resample_raster",
            "clip_mask": "clip_raster_with_shapefile",
            "focal_statistics": "focal_statistics",
            "band_math": "raster_algebra, weighted_band_sum, compute_ndvi",
        },
    }


@gis_mcp.tool()
def mosaic_rasters(
    raster_paths: List[str],
    output_path: str,
    method: str = "first",
    nodata: Optional[float] = None,
    resolution: Optional[float] = None,
) -> Dict[str, Any]:
    """Mosaic rasters onto one grid. method is first, last, min, max, or mean."""
    sources = []
    try:
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.warp import reproject
        from rasterio.windows import Window
        from rasterio.windows import transform as window_transform

        if not raster_paths:
            raise ValueError("raster_paths must contain at least one raster.")
        method = method.lower()
        if method not in {"first", "last", "min", "max", "mean"}:
            raise ValueError("method must be first, last, min, max, or mean.")

        sources = [open_raster(path) for path in raster_paths]
        ref = sources[0]
        if ref.crs is None:
            raise ValueError("The first raster has no CRS.")
        for src in sources[1:]:
            if src.crs is None:
                raise ValueError("Every mosaic input must have a CRS.")

        dst_nodata = nodata if nodata is not None else ref.nodata
        if dst_nodata is None:
            dst_nodata = -9999.0

        left = min(src.bounds.left for src in sources)
        bottom = min(src.bounds.bottom for src in sources)
        right = max(src.bounds.right for src in sources)
        top = max(src.bounds.top for src in sources)
        res_x = float(resolution) if resolution else abs(float(ref.res[0]))
        res_y = float(resolution) if resolution else abs(float(ref.res[1]))
        if res_x <= 0 or res_y <= 0:
            raise ValueError("resolution must be positive.")
        width = max(1, int(np.ceil((right - left) / res_x)))
        height = max(1, int(np.ceil((top - bottom) / res_y)))
        transform = rasterio.transform.from_origin(left, top, res_x, res_y)
        count = ref.count
        dtype = "float32"

        resolved = resolve_output_path(output_path)
        profile = {
            "driver": "GTiff",
            "height": height,
            "width": width,
            "count": count,
            "dtype": dtype,
            "crs": ref.crs,
            "transform": transform,
            "nodata": dst_nodata,
            "tiled": True,
            "blockxsize": 256,
            "blockysize": 256,
        }

        with rasterio.open(str(resolved), "w", **profile) as dst:
            for _, window in dst.block_windows(1):
                window = Window(
                    window.col_off,
                    window.row_off,
                    min(window.width, width - window.col_off),
                    min(window.height, height - window.row_off),
                )
                dest_transform = window_transform(window, transform)
                stacked = []
                for src in sources:
                    dest = np.full((count, int(window.height), int(window.width)), dst_nodata, dtype=dtype)
                    for band in range(1, count + 1):
                        src_band = band if band <= src.count else src.count
                        reproject(
                            source=rasterio.band(src, src_band),
                            destination=dest[band - 1],
                            src_transform=src.transform,
                            src_crs=src.crs,
                            src_nodata=src.nodata,
                            dst_transform=dest_transform,
                            dst_crs=ref.crs,
                            dst_nodata=dst_nodata,
                            resampling=Resampling.bilinear,
                        )
                    stacked.append(dest)
                mosaic = _combine_stack(stacked, method, dst_nodata)
                dst.write(mosaic, window=window)

        return raster_success(
            str(resolved),
            f"Mosaic completed with method '{method}'.",
            extra={"inputs": len(raster_paths), "method": method},
        )
    except Exception as exc:
        logger.error("Error in mosaic_rasters: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        for src in sources:
            try:
                src.close()
            except Exception:
                pass


def _combine_stack(stacked: Sequence[np.ndarray], method: str, nodata: float) -> np.ndarray:
    cube = np.stack(stacked, axis=0)
    valid = cube != nodata
    if method == "first":
        out = np.full(cube.shape[1:], nodata, dtype=cube.dtype)
        for layer in cube:
            take = (out == nodata) & (layer != nodata)
            out[take] = layer[take]
        return out
    if method == "last":
        out = np.full(cube.shape[1:], nodata, dtype=cube.dtype)
        for layer in cube:
            take = layer != nodata
            out[take] = layer[take]
        return out
    masked = np.ma.array(cube, mask=~valid)
    if method == "min":
        reduced = np.ma.min(masked, axis=0)
    elif method == "max":
        reduced = np.ma.max(masked, axis=0)
    else:
        reduced = np.ma.mean(masked, axis=0)
    return np.ma.filled(reduced, nodata).astype(cube.dtype)


@gis_mcp.tool()
def raster_calculator(
    expression: str,
    rasters: Dict[str, str],
    output_path: str,
    band: int = 1,
    nodata: Optional[float] = None,
) -> Dict[str, Any]:
    """Evaluate a raster expression such as '(nir-red)/(nir+red)' and save the result."""
    opened = {}
    try:
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.warp import reproject
        from rasterio.windows import Window
        from rasterio.windows import transform as window_transform

        if not rasters:
            raise ValueError("rasters must map expression names to raster paths.")
        opened = {name: open_raster(path) for name, path in rasters.items()}
        ref_name = next(iter(opened))
        ref = opened[ref_name]
        if ref.crs is None:
            raise ValueError("Raster inputs must have a CRS.")
        dst_nodata = nodata if nodata is not None else (ref.nodata if ref.nodata is not None else -9999.0)

        resolved = resolve_output_path(output_path)
        profile = ref.profile.copy()
        profile.update(dtype="float32", count=1, nodata=dst_nodata, driver="GTiff")

        with rasterio.open(str(resolved), "w", **profile) as dst:
            for _, window in dst.block_windows(1):
                window = Window(
                    window.col_off,
                    window.row_off,
                    min(window.width, ref.width - window.col_off),
                    min(window.height, ref.height - window.row_off),
                )
                names = {}
                dest_transform = window_transform(window, ref.transform)
                for name, src in opened.items():
                    data = np.full((int(window.height), int(window.width)), dst_nodata, dtype="float32")
                    src_band = band if src.count >= band else 1
                    reproject(
                        source=rasterio.band(src, src_band),
                        destination=data,
                        src_transform=src.transform,
                        src_crs=src.crs,
                        src_nodata=src.nodata,
                        dst_transform=dest_transform,
                        dst_crs=ref.crs,
                        dst_nodata=dst_nodata,
                        resampling=Resampling.bilinear,
                    )
                    names[name] = np.ma.masked_equal(data, dst_nodata)
                result = safe_eval_raster(expression, names)
                result = np.asarray(result, dtype="float32")
                mask = np.zeros(result.shape, dtype=bool)
                for value in names.values():
                    mask |= np.ma.getmaskarray(value)
                result = np.where(mask | ~np.isfinite(result), dst_nodata, result)
                dst.write(result.astype("float32"), 1, window=window)

        return raster_success(
            str(resolved),
            "Raster calculation completed successfully.",
            extra={"expression": expression, "variables": list(rasters)},
        )
    except Exception as exc:
        logger.error("Error in raster_calculator: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        for src in opened.values():
            try:
                src.close()
            except Exception:
                pass
