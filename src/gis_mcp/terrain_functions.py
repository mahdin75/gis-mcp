"""Terrain and surface analysis from elevation rasters."""

from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from .analysis_common import (
    MAX_VIEWSHED_SIDE,
    cell_sizes_meters,
    open_raster,
    raster_success,
    read_band_masked,
    resolve_output_path,
    vector_result,
    write_raster,
)
from .mcp import gis_mcp

logger = logging.getLogger(__name__)


@gis_mcp.resource("gis://terrain/operations")
def get_terrain_operations() -> Dict[str, List[str]]:
    """List terrain and surface analysis operations."""
    return {
        "operations": [
            "slope",
            "aspect",
            "contour_lines",
            "viewshed",
            "terrain_ruggedness_index",
            "topographic_position_index",
            "hillshade",
        ]
    }


def _elevation_and_profile(raster_path: str):
    src = open_raster(raster_path)
    elevation = read_band_masked(src, 1)
    dx, dy = cell_sizes_meters(src)
    profile = src.profile.copy()
    nodata = src.nodata if src.nodata is not None else -9999.0
    filled = np.ma.filled(elevation, np.nan)
    return src, filled, profile, nodata, dx, dy


def _horn_derivatives(elevation: np.ndarray, dx: float, dy: float) -> tuple:
    padded = np.pad(elevation, 1, mode="edge")
    z1 = padded[:-2, :-2]
    z2 = padded[:-2, 1:-1]
    z3 = padded[:-2, 2:]
    z4 = padded[1:-1, :-2]
    z6 = padded[1:-1, 2:]
    z7 = padded[2:, :-2]
    z8 = padded[2:, 1:-1]
    z9 = padded[2:, 2:]
    dzdx = ((z3 + 2 * z6 + z9) - (z1 + 2 * z4 + z7)) / (8.0 * dx)
    dzdy = ((z7 + 2 * z8 + z9) - (z1 + 2 * z2 + z3)) / (8.0 * dy)
    return dzdx, dzdy


def _write_terrain_raster(output_path: Optional[str], array: np.ndarray, profile: dict, nodata: float, default_name: str):
    out = np.where(np.isfinite(array), array, nodata).astype("float32")
    profile = profile.copy()
    profile.update(dtype="float32", count=1, nodata=nodata)
    if not output_path:
        output_path = default_name
    saved = write_raster(output_path, out, profile, nodata=nodata)
    return saved


@gis_mcp.tool()
def slope(
    raster_path: str,
    output_path: str = None,
    units: str = "degrees",
) -> Dict[str, Any]:
    """Compute slope from an elevation raster. units is degrees or percent."""
    src = None
    try:
        src, elevation, profile, nodata, dx, dy = _elevation_and_profile(raster_path)
        units = units.lower()
        if units not in {"degrees", "percent"}:
            raise ValueError("units must be 'degrees' or 'percent'.")
        dzdx, dzdy = _horn_derivatives(elevation, dx, dy)
        rise_run = np.sqrt(dzdx * dzdx + dzdy * dzdy)
        if units == "percent":
            result = rise_run * 100.0
        else:
            result = np.degrees(np.arctan(rise_run))
        result = np.where(np.isfinite(elevation), result, np.nan)
        saved = _write_terrain_raster(output_path, result, profile, nodata, "slope.tif")
        return raster_success(
            saved,
            f"Slope computed in {units}.",
            extra={
                "units": units,
                "cell_size_meters": [dx, dy],
                "geographic_crs": bool(src.crs.is_geographic) if src.crs else False,
            },
        )
    except Exception as exc:
        logger.error("Error in slope: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        if src is not None:
            src.close()


@gis_mcp.tool()
def aspect(
    raster_path: str,
    output_path: str = None,
) -> Dict[str, Any]:
    """Compute aspect in degrees clockwise from north. Flat cells are -1."""
    src = None
    try:
        src, elevation, profile, nodata, dx, dy = _elevation_and_profile(raster_path)
        dzdx, dzdy = _horn_derivatives(elevation, dx, dy)
        aspect_rad = np.arctan2(dzdy, -dzdx)
        aspect_deg = np.degrees(aspect_rad)
        aspect_deg = np.where(aspect_deg < 0, 90.0 - aspect_deg, 450.0 - aspect_deg)
        aspect_deg = np.mod(aspect_deg, 360.0)
        flat = (np.abs(dzdx) < 1e-12) & (np.abs(dzdy) < 1e-12)
        aspect_deg = np.where(flat, -1.0, aspect_deg)
        aspect_deg = np.where(np.isfinite(elevation), aspect_deg, np.nan)
        saved = _write_terrain_raster(output_path, aspect_deg, profile, nodata, "aspect.tif")
        return raster_success(
            saved,
            "Aspect computed in degrees clockwise from north.",
            extra={"flat_value": -1, "cell_size_meters": [dx, dy]},
        )
    except Exception as exc:
        logger.error("Error in aspect: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        if src is not None:
            src.close()


@gis_mcp.tool()
def terrain_ruggedness_index(
    raster_path: str,
    output_path: str = None,
) -> Dict[str, Any]:
    """Compute Riley Terrain Ruggedness Index from an elevation raster."""
    src = None
    try:
        src, elevation, profile, nodata, dx, dy = _elevation_and_profile(raster_path)
        padded = np.pad(elevation, 1, mode="edge")
        center = padded[1:-1, 1:-1]
        acc = np.zeros_like(center, dtype="float64")
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                neighbor = padded[1 + dr : 1 + dr + center.shape[0], 1 + dc : 1 + dc + center.shape[1]]
                acc += (neighbor - center) ** 2
        tri = np.sqrt(acc)
        tri = np.where(np.isfinite(elevation), tri, np.nan)
        saved = _write_terrain_raster(output_path, tri, profile, nodata, "tri.tif")
        return raster_success(saved, "Terrain Ruggedness Index computed.", extra={"cell_size_meters": [dx, dy]})
    except Exception as exc:
        logger.error("Error in terrain_ruggedness_index: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        if src is not None:
            src.close()


@gis_mcp.tool()
def topographic_position_index(
    raster_path: str,
    output_path: str = None,
    size: int = 3,
) -> Dict[str, Any]:
    """Compute Topographic Position Index as elevation minus neighborhood mean."""
    src = None
    try:
        if size < 3 or size % 2 == 0:
            raise ValueError("size must be an odd integer >= 3.")
        src, elevation, profile, nodata, dx, dy = _elevation_and_profile(raster_path)
        radius = size // 2
        padded = np.pad(elevation, radius, mode="edge")
        total = np.zeros_like(elevation, dtype="float64")
        count = np.zeros_like(elevation, dtype="float64")
        rows, cols = elevation.shape
        for dr in range(-radius, radius + 1):
            for dc in range(-radius, radius + 1):
                window = padded[radius + dr : radius + dr + rows, radius + dc : radius + dc + cols]
                valid = np.isfinite(window)
                total += np.where(valid, window, 0.0)
                count += valid.astype("float64")
        mean = np.divide(total, count, out=np.full_like(total, np.nan), where=count > 0)
        tpi = elevation - mean
        tpi = np.where(np.isfinite(elevation), tpi, np.nan)
        saved = _write_terrain_raster(output_path, tpi, profile, nodata, "tpi.tif")
        return raster_success(
            saved,
            "Topographic Position Index computed.",
            extra={"size": size, "cell_size_meters": [dx, dy]},
        )
    except Exception as exc:
        logger.error("Error in topographic_position_index: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        if src is not None:
            src.close()


@gis_mcp.tool()
def contour_lines(
    raster_path: str,
    output_path: str,
    interval: Optional[float] = None,
    levels: Optional[List[float]] = None,
    base: float = 0.0,
    max_features: int = 5,
    offset: int = 0,
    include_geometry: bool = True,
    precision: Optional[int] = None,
) -> Dict[str, Any]:
    """Generate contour lines from an elevation raster and save them as vector features."""
    src = None
    try:
        import geopandas as gpd
        from shapely.geometry import LineString
        from shapely.ops import linemerge

        src, elevation, profile, nodata, dx, dy = _elevation_and_profile(raster_path)
        finite = elevation[np.isfinite(elevation)]
        if finite.size == 0:
            raise ValueError("Elevation raster contains no valid cells.")
        zmin = float(np.min(finite))
        zmax = float(np.max(finite))
        if levels is None:
            if interval is None:
                interval = max((zmax - zmin) / 10.0, 1e-6)
            if interval <= 0:
                raise ValueError("interval must be positive.")
            start = math.ceil((zmin - base) / interval) * interval + base
            levels = list(np.arange(start, zmax + interval * 0.5, interval))
        if not levels:
            raise ValueError("No contour levels were generated for this raster.")

        transform = src.transform
        records = []
        for level in levels:
            segments = _marching_squares(elevation, float(level), transform)
            if not segments:
                continue
            merged = linemerge(segments)
            geoms = list(getattr(merged, "geoms", [merged]))
            for geom in geoms:
                if geom.is_empty:
                    continue
                if geom.geom_type == "LineString":
                    records.append({"elevation": float(level), "geometry": geom})
                elif geom.geom_type == "MultiLineString":
                    for part in geom.geoms:
                        records.append({"elevation": float(level), "geometry": part})

        if records:
            gdf = gpd.GeoDataFrame(records, geometry="geometry", crs=src.crs)
        else:
            gdf = gpd.GeoDataFrame({"elevation": []}, geometry=[], crs=src.crs)

        return vector_result(
            gdf,
            message="Contour lines generated successfully.",
            output_path=output_path,
            max_features=max_features,
            offset=offset,
            include_geometry=include_geometry,
            precision=precision,
            extra={"levels": [float(v) for v in levels], "interval": interval, "zmin": zmin, "zmax": zmax},
        )
    except Exception as exc:
        logger.error("Error in contour_lines: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        if src is not None:
            src.close()


def _pixel_to_xy(transform, col: float, row: float) -> tuple:
    x, y = transform * (col + 0.5, row + 0.5)
    return float(x), float(y)


def _interp(p1, p2, v1, v2, level):
    if v1 == v2:
        t = 0.5
    else:
        t = (level - v1) / (v2 - v1)
    t = min(1.0, max(0.0, t))
    return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))


def _marching_squares(elevation: np.ndarray, level: float, transform) -> list:
    from shapely.geometry import LineString

    rows, cols = elevation.shape
    segments = []
    for r in range(rows - 1):
        for c in range(cols - 1):
            z = [elevation[r, c], elevation[r, c + 1], elevation[r + 1, c + 1], elevation[r + 1, c]]
            if not all(np.isfinite(v) for v in z):
                continue
            idx = 0
            if z[0] >= level:
                idx |= 1
            if z[1] >= level:
                idx |= 2
            if z[2] >= level:
                idx |= 4
            if z[3] >= level:
                idx |= 8
            if idx in {0, 15}:
                continue
            pts = [
                _pixel_to_xy(transform, c, r),
                _pixel_to_xy(transform, c + 1, r),
                _pixel_to_xy(transform, c + 1, r + 1),
                _pixel_to_xy(transform, c, r + 1),
            ]
            edges = {
                "top": _interp(pts[0], pts[1], z[0], z[1], level),
                "right": _interp(pts[1], pts[2], z[1], z[2], level),
                "bottom": _interp(pts[3], pts[2], z[3], z[2], level),
                "left": _interp(pts[0], pts[3], z[0], z[3], level),
            }
            pairs = {
                1: [("left", "top")],
                2: [("top", "right")],
                3: [("left", "right")],
                4: [("right", "bottom")],
                5: [("left", "top"), ("right", "bottom")],
                6: [("top", "bottom")],
                7: [("left", "bottom")],
                8: [("bottom", "left")],
                9: [("top", "bottom")],
                10: [("top", "right"), ("bottom", "left")],
                11: [("right", "bottom")],
                12: [("left", "right")],
                13: [("top", "right")],
                14: [("left", "top")],
            }
            for a, b in pairs.get(idx, []):
                segments.append(LineString([edges[a], edges[b]]))
    return segments


@gis_mcp.tool()
def viewshed(
    raster_path: str,
    observer_x: float,
    observer_y: float,
    output_path: str = None,
    observer_height: float = 1.7,
    target_height: float = 0.0,
    max_distance: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute a binary viewshed from an observer location on an elevation raster."""
    src = None
    try:
        src, elevation, profile, nodata, dx, dy = _elevation_and_profile(raster_path)
        rows, cols = elevation.shape
        if rows > MAX_VIEWSHED_SIDE or cols > MAX_VIEWSHED_SIDE:
            raise ValueError(
                f"Viewshed currently supports rasters up to {MAX_VIEWSHED_SIDE}x{MAX_VIEWSHED_SIDE} cells. "
                "Resample the DEM first."
            )
        inv = ~src.transform
        col_f, row_f = inv * (observer_x, observer_y)
        obs_col = int(round(col_f - 0.5))
        obs_row = int(round(row_f - 0.5))
        if not (0 <= obs_row < rows and 0 <= obs_col < cols):
            raise ValueError("Observer coordinates fall outside the raster extent.")
        if not np.isfinite(elevation[obs_row, obs_col]):
            raise ValueError("Observer cell has NoData elevation.")

        visible = np.zeros((rows, cols), dtype="uint8")
        visible[obs_row, obs_col] = 1
        obs_z = float(elevation[obs_row, obs_col]) + float(observer_height)
        max_dist_m = None if max_distance is None else float(max_distance)

        for r in range(rows):
            for c in range(cols):
                if r == obs_row and c == obs_col:
                    continue
                if not np.isfinite(elevation[r, c]):
                    continue
                dist = math.hypot((c - obs_col) * dx, (r - obs_row) * dy)
                if max_dist_m is not None and dist > max_dist_m:
                    continue
                if _line_of_sight(elevation, obs_row, obs_col, r, c, obs_z, float(target_height)):
                    visible[r, c] = 1

        profile = profile.copy()
        profile.update(dtype="uint8", count=1, nodata=0)
        saved_path = output_path or "viewshed.tif"
        saved = write_raster(saved_path, visible, profile, nodata=0)
        visible_count = int(visible.sum())
        return raster_success(
            saved,
            "Viewshed computed successfully.",
            extra={
                "observer": [observer_x, observer_y],
                "observer_height": observer_height,
                "target_height": target_height,
                "visible_cells": visible_count,
                "cell_size_meters": [dx, dy],
            },
        )
    except Exception as exc:
        logger.error("Error in viewshed: %s", exc)
        return {"status": "error", "message": str(exc)}
    finally:
        if src is not None:
            src.close()


def _line_of_sight(elevation, r0, c0, r1, c1, obs_z, target_height) -> bool:
    steps = int(max(abs(r1 - r0), abs(c1 - c0)))
    if steps <= 0:
        return True
    target_z = float(elevation[r1, c1]) + target_height
    for i in range(1, steps):
        t = i / steps
        r = r0 + (r1 - r0) * t
        c = c0 + (c1 - c0) * t
        z = _sample_bilinear(elevation, r, c)
        if not np.isfinite(z):
            return False
        los_z = obs_z + (target_z - obs_z) * t
        if z > los_z + 1e-6:
            return False
    return True


def _sample_bilinear(elevation: np.ndarray, row: float, col: float) -> float:
    rows, cols = elevation.shape
    if row < 0 or col < 0 or row > rows - 1 or col > cols - 1:
        return float("nan")
    r0 = int(math.floor(row))
    c0 = int(math.floor(col))
    r1 = min(r0 + 1, rows - 1)
    c1 = min(c0 + 1, cols - 1)
    dr = row - r0
    dc = col - c0
    z00 = elevation[r0, c0]
    z01 = elevation[r0, c1]
    z10 = elevation[r1, c0]
    z11 = elevation[r1, c1]
    if not all(np.isfinite(v) for v in (z00, z01, z10, z11)):
        nearest = elevation[int(round(row)), int(round(col))]
        return float(nearest)
    return float(
        z00 * (1 - dr) * (1 - dc)
        + z01 * (1 - dr) * dc
        + z10 * dr * (1 - dc)
        + z11 * dr * dc
    )
