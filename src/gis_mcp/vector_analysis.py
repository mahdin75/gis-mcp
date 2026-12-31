"""Priority 1 vector analysis tools that are not already covered by GeoPandas overlays."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from .analysis_common import (
    align_crs,
    load_vector,
    make_valid_geometries,
    vector_result,
)
from .mcp import gis_mcp

logger = logging.getLogger(__name__)


@gis_mcp.resource("gis://vector/analysis")
def get_vector_analysis_operations() -> Dict[str, Any]:
    """List Priority 1 vector analysis operations."""
    return {
        "operations": ["split_vector"],
        "already_available": {
            "dissolve": "dissolve_gpd",
            "clip": "clip_vector",
            "erase": "overlay_gpd with how='difference'",
            "union": "overlay_gpd with how='union'",
            "symmetric_difference": "overlay_gpd with how='symmetric_difference'",
            "identity": "overlay_gpd with how='identity'",
            "spatial_join": "sjoin_gpd",
            "nearest_spatial_join": "sjoin_nearest_gpd",
        },
    }


@gis_mcp.tool()
def split_vector(
    gdf_path: str,
    splitter_path: str,
    output_path: str = None,
    max_features: int = 5,
    offset: int = 0,
    columns: Optional[str] = None,
    include_geometry: bool = True,
    precision: Optional[int] = None,
) -> Dict[str, Any]:
    """Split polygons or lines with line or polygon boundaries and keep attributes."""
    try:
        import geopandas as gpd
        from shapely.ops import split as shapely_split
        from shapely.ops import unary_union

        source = make_valid_geometries(load_vector(gdf_path))
        splitter = make_valid_geometries(load_vector(splitter_path))
        splitter = align_crs(source, splitter, splitter_path)
        if source.empty:
            return vector_result(
                source,
                message="Split completed with an empty input layer.",
                output_path=output_path,
                max_features=max_features,
                offset=offset,
                columns=columns,
                include_geometry=include_geometry,
                precision=precision,
            )
        if splitter.empty:
            return vector_result(
                source,
                message="Splitter layer is empty; input features were returned unchanged.",
                output_path=output_path,
                max_features=max_features,
                offset=offset,
                columns=columns,
                include_geometry=include_geometry,
                precision=precision,
            )

        splitter_types = set(splitter.geometry.geom_type.unique())
        if splitter_types & {"Polygon", "MultiPolygon"}:
            blades = unary_union(splitter.boundary)
        elif splitter_types & {"LineString", "MultiLineString", "LinearRing"}:
            blades = unary_union(splitter.geometry)
        else:
            raise ValueError("Splitter geometries must be lines or polygons.")

        rows = []
        geom_name = source.geometry.name
        for _, feature in source.iterrows():
            geom = feature.geometry
            if geom is None or geom.is_empty:
                continue
            pieces = _split_geometry(geom, blades, shapely_split)
            attrs = feature.drop(labels=[geom_name]).to_dict()
            for piece in pieces:
                if piece is None or piece.is_empty:
                    continue
                row = dict(attrs)
                row[geom_name] = piece
                rows.append(row)

        if rows:
            result = gpd.GeoDataFrame(rows, geometry=geom_name, crs=source.crs)
            result = result.explode(index_parts=False, ignore_index=True)
        else:
            result = source.iloc[0:0].copy()

        return vector_result(
            result,
            message="Split completed successfully.",
            output_path=output_path,
            max_features=max_features,
            offset=offset,
            columns=columns,
            include_geometry=include_geometry,
            precision=precision,
            extra={"input_features": int(len(source)), "splitter_features": int(len(splitter))},
        )
    except Exception as exc:
        logger.error("Error in split_vector: %s", exc)
        return {"status": "error", "message": str(exc)}


def _split_geometry(geom, blades, shapely_split):
    geom_type = geom.geom_type
    if geom_type in {"Polygon", "MultiPolygon"}:
        if not geom.intersects(blades):
            return [geom]
        try:
            result = shapely_split(geom, blades)
        except Exception:
            return [geom]
        return list(getattr(result, "geoms", [result]))
    if geom_type in {"LineString", "MultiLineString", "LinearRing"}:
        if not geom.intersects(blades):
            return [geom]
        try:
            result = shapely_split(geom, blades)
        except Exception:
            difference = geom.difference(blades)
            return list(getattr(difference, "geoms", [difference]))
        return list(getattr(result, "geoms", [result]))
    if geom_type in {"GeometryCollection"}:
        pieces = []
        for part in geom.geoms:
            pieces.extend(_split_geometry(part, blades, shapely_split))
        return pieces
    return [geom]
