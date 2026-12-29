"""``show_map``: display vector layers on an interactive map in MCP Apps clients."""

from __future__ import annotations

import json
import logging
import math
import os
import re
from typing import Any, Dict, List, Optional

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from fastmcp.tools.tool import ToolResult
from pydantic import BaseModel, ConfigDict, Field
from pyproj import CRS
from shapely import wkt as shapely_wkt

from ..gdf_cache import read_vector
from ..mcp import gis_mcp
from ..storage_config import get_storage_path
from .inputs import VECTOR_EXTENSIONS, clean_path, extension, is_wkt, split_ewkt
from .viewer import VIEWER_URI, register_viewer

logger = logging.getLogger(__name__)

MAX_LAYERS = 10
MAX_FEATURES = 2000
MAX_COORDINATES = 50000
SIMPLIFY_ABOVE = 10000
MAX_ATTRIBUTES = 20
MAX_TEXT = 200
PRECISION = 6

META_KEY = "gis-mcp/map"

PALETTE = [
    "#2563eb",
    "#dc2626",
    "#16a34a",
    "#d97706",
    "#7c3aed",
    "#0891b2",
    "#db2777",
    "#65a30d",
    "#ea580c",
    "#475569",
]

_COLOR_PATTERN = re.compile(r"^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|[a-zA-Z]{3,20})$")


class MapLayer(BaseModel):
    model_config = ConfigDict(extra="ignore")

    data: str = Field(description="Vector file path or WKT geometry.")
    name: Optional[str] = Field(None, description="Layer name shown in the legend.")
    color: Optional[str] = Field(None, description="Hex or named CSS color.")
    crs: Optional[str] = Field(None, description="Source CRS for WKT, default EPSG:4326.")


class _LayerError(ValueError):
    """An error whose message is safe to return to the client."""


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _find_file(value: str) -> str:
    path = clean_path(value)
    if extension(path) not in VECTOR_EXTENSIONS:
        raise _LayerError("data must be a supported vector file or a WKT geometry")
    if os.path.exists(path):
        return path
    if not os.path.isabs(path):
        stored = os.path.join(str(get_storage_path()), path)
        if os.path.exists(stored):
            return stored
    raise _LayerError("vector file was not found")


def _parse_crs(value: str) -> CRS:
    try:
        return CRS.from_user_input(value)
    except Exception as exc:
        raise _LayerError("invalid crs") from exc


def _load_layer(layer: MapLayer, index: int) -> tuple[gpd.GeoDataFrame, str]:
    data = layer.data or ""
    if not data.strip():
        raise _LayerError("data is empty")

    if is_wkt(data):
        text, embedded_crs = split_ewkt(data)
        try:
            geometry = shapely_wkt.loads(text)
        except Exception as exc:
            raise _LayerError("could not parse WKT geometry") from exc
        crs = _parse_crs(layer.crs or embedded_crs or "EPSG:4326")
        gdf = gpd.GeoDataFrame(geometry=[geometry], crs=crs)
        return gdf, f"Layer {index + 1}"

    path = _find_file(data)
    try:
        gdf = read_vector(path)
    except Exception as exc:
        logger.warning("show_map could not read %s: %s", path, exc)
        raise _LayerError("could not read the vector file") from exc
    if not isinstance(gdf, gpd.GeoDataFrame) or getattr(gdf, "_geometry_column_name", None) is None:
        raise _LayerError("file has no geometry")

    if gdf.crs is None:
        gdf = gdf.set_crs(_parse_crs(layer.crs or "EPSG:4326"))
    stem = os.path.splitext(os.path.basename(path.rstrip("/\\")))[0]
    return gdf, stem or f"Layer {index + 1}"


def _to_wgs84(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    geometry = gdf.geometry
    gdf = gdf[geometry.notna() & ~geometry.is_empty]
    if gdf.empty:
        raise _LayerError("layer has no geometry")
    try:
        if not gdf.crs.equals(CRS.from_epsg(4326), ignore_axis_order=True):
            gdf = gdf.to_crs(epsg=4326)
    except Exception as exc:
        raise _LayerError("could not reproject layer to EPSG:4326") from exc

    bounds = gdf.total_bounds
    if not np.all(np.isfinite(bounds)):
        raise _LayerError("layer coordinates could not be reprojected; check crs")
    minx, miny, maxx, maxy = bounds
    if minx < -180.5 or maxx > 180.5 or miny < -90.5 or maxy > 90.5:
        raise _LayerError("coordinates are outside longitude/latitude range; set crs")
    return gdf


def _share(counts: List[int], budget: int) -> List[int]:
    """Split ``budget`` across layers, giving unused shares to larger layers."""
    shares = [0] * len(counts)
    remaining = budget
    order = sorted(range(len(counts)), key=lambda i: counts[i])
    for position, i in enumerate(order):
        fair = remaining // (len(counts) - position)
        shares[i] = min(counts[i], fair)
        remaining -= shares[i]
    return shares


def _sample(gdf: gpd.GeoDataFrame, limit: int) -> gpd.GeoDataFrame:
    if len(gdf) <= limit:
        return gdf
    positions = np.linspace(0, len(gdf) - 1, num=limit).astype(int)
    return gdf.iloc[positions]


def _coord_count(geometries: np.ndarray) -> int:
    return int(shapely.get_num_coordinates(geometries).sum())


def _simplify(geometries: np.ndarray, budget: int) -> tuple[np.ndarray, bool]:
    if _coord_count(geometries) <= budget:
        return geometries, False
    minx, miny, maxx, maxy = shapely.total_bounds(geometries)
    span = max(maxx - minx, maxy - miny, 1e-6)
    tolerance = span / 4000
    simplified = geometries
    for _ in range(12):
        simplified = shapely.simplify(geometries, tolerance, preserve_topology=True)
        if _coord_count(simplified) <= budget:
            break
        tolerance *= 2
    return simplified, True


def _attribute(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return round(number, PRECISION) if math.isfinite(number) else None
    if isinstance(value, str):
        return _text(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return _text(value)


def _properties(gdf: gpd.GeoDataFrame) -> List[Dict[str, Any]]:
    columns = [c for c in gdf.columns if c != gdf.geometry.name][:MAX_ATTRIBUTES]
    if not columns:
        return [{} for _ in range(len(gdf))]
    names = [_text(c, 60) for c in columns]
    rows = []
    for values in gdf[columns].itertuples(index=False, name=None):
        row = {}
        for name, value in zip(names, values):
            cleaned = _attribute(value)
            if cleaned is not None:
                row[name] = cleaned
        rows.append(row)
    return rows


def _round_coords(coords: Any) -> Any:
    if coords and isinstance(coords[0], (int, float)):
        return [round(coords[0], PRECISION), round(coords[1], PRECISION)]
    return [_round_coords(item) for item in coords]


def _geojson(geometry: Any) -> Dict[str, Any]:
    data = json.loads(shapely.to_geojson(geometry))

    def clean(item: Dict[str, Any]) -> Dict[str, Any]:
        if item["type"] == "GeometryCollection":
            return {"type": item["type"], "geometries": [clean(g) for g in item["geometries"]]}
        return {"type": item["type"], "coordinates": _round_coords(item["coordinates"])}

    return clean(data)


def _bounds(values: Any) -> List[float]:
    return [round(float(v), PRECISION) for v in values]


def _color(value: Optional[str], index: int) -> str:
    if value and _COLOR_PATTERN.match(value.strip()):
        return value.strip()
    return PALETTE[index % len(PALETTE)]


def build_map(layers: List[MapLayer]) -> tuple[Dict[str, Any], Dict[str, Any]]:
    """Return the summary for the model and the geometry payload for the viewer."""
    if not layers:
        raise _LayerError("layers must contain at least one layer")
    if len(layers) > MAX_LAYERS:
        raise _LayerError(f"at most {MAX_LAYERS} layers are allowed")

    loaded = []
    for index, layer in enumerate(layers):
        try:
            gdf, default_name = _load_layer(layer, index)
            gdf = _to_wgs84(gdf)
        except _LayerError as exc:
            raise _LayerError(f"layer {index + 1}: {exc}") from exc
        name = _text(layer.name.strip(), 100) if layer.name and layer.name.strip() else _text(default_name, 100)
        loaded.append((layer, name, gdf))

    feature_shares = _share([len(gdf) for _, _, gdf in loaded], MAX_FEATURES)
    prepared = []
    for (layer, name, gdf), share in zip(loaded, feature_shares):
        shown = _sample(gdf, share)
        geometries = shapely.force_2d(np.asarray(shown.geometry.values, dtype=object))
        prepared.append((layer, name, gdf, shown, geometries))

    counts = [_coord_count(item[4]) for item in prepared]
    target = min(SIMPLIFY_ABOVE, MAX_COORDINATES)
    coord_shares = _share(counts, target)

    summaries = []
    payloads = []
    used = 0
    for index, ((layer, name, gdf, shown, geometries), share) in enumerate(
        zip(prepared, coord_shares)
    ):
        geometries, simplified = _simplify(geometries, share)
        properties = _properties(shown)
        features = []
        for geometry, props in zip(geometries, properties):
            size = int(shapely.get_num_coordinates(geometry))
            if used + size > MAX_COORDINATES:
                break
            used += size
            features.append(
                {"type": "Feature", "geometry": _geojson(geometry), "properties": props}
            )

        bounds = _bounds(gdf.total_bounds)
        summary = {"name": name, "features": len(gdf), "bounds": bounds}
        if len(features) < len(gdf):
            summary["shown"] = len(features)
        if simplified:
            summary["simplified"] = True
        summaries.append(summary)
        payloads.append(
            {
                "name": name,
                "color": _color(layer.color, index),
                "bounds": bounds,
                "geojson": {"type": "FeatureCollection", "features": features},
            }
        )

    all_bounds = np.array([item["bounds"] for item in summaries])
    overall = _bounds(
        [
            all_bounds[:, 0].min(),
            all_bounds[:, 1].min(),
            all_bounds[:, 2].max(),
            all_bounds[:, 3].max(),
        ]
    )
    summary = {"status": "success", "layers": summaries, "bounds": overall}
    payload = {"layers": payloads, "bounds": overall}
    return summary, payload


register_viewer(gis_mcp)


@gis_mcp.tool(meta={"ui": {"resourceUri": VIEWER_URI}})
def show_map(layers: List[MapLayer]) -> ToolResult:
    """Show vector files or WKT geometries on an interactive map."""
    try:
        summary, payload = build_map(layers)
    except _LayerError as exc:
        error = {"status": "error", "message": f"show_map failed: {exc}"}
        return ToolResult(content=error, structured_content=error)
    except Exception:
        logger.exception("show_map failed")
        error = {"status": "error", "message": "show_map failed: could not build the map"}
        return ToolResult(content=error, structured_content=error)
    return ToolResult(content=summary, structured_content=summary, meta={META_KEY: payload})
