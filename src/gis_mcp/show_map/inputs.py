"""Shared input detection for map tools."""

from __future__ import annotations

import os
import re

VECTOR_EXTENSIONS = frozenset(
    {
        ".geojson",
        ".json",
        ".geojsonl",
        ".geojsons",
        ".gpkg",
        ".shp",
        ".kml",
        ".kmz",
        ".gml",
        ".gpx",
        ".fgb",
        ".gdb",
        ".sqlite",
        ".tab",
        ".mif",
        ".dxf",
        ".topojson",
        ".zip",
    }
)

RASTER_EXTENSIONS = frozenset({".tif", ".tiff", ".img", ".jp2", ".vrt", ".asc", ".nc"})

_WKT_PATTERN = re.compile(
    r"^\s*(?:SRID\s*=\s*\d+\s*;\s*)?"
    r"(?:POINT|LINESTRING|LINEARRING|POLYGON|MULTIPOINT|MULTILINESTRING|MULTIPOLYGON|"
    r"GEOMETRYCOLLECTION|TRIANGLE|TIN|POLYHEDRALSURFACE|CIRCULARSTRING|COMPOUNDCURVE|"
    r"CURVEPOLYGON|MULTICURVE|MULTISURFACE)"
    r"\s*(?:ZM|Z|M)?\s*(?:\(|EMPTY\b)",
    re.IGNORECASE,
)

_EWKT_PATTERN = re.compile(r"^\s*SRID\s*=\s*(\d+)\s*;\s*", re.IGNORECASE)


def is_wkt(value: str) -> bool:
    """Return True when ``value`` looks like a WKT or EWKT geometry."""
    return isinstance(value, str) and _WKT_PATTERN.match(value) is not None


def split_ewkt(value: str) -> tuple[str, str | None]:
    """Split an optional ``SRID=...;`` prefix from a WKT string."""
    match = _EWKT_PATTERN.match(value)
    if match:
        return value[match.end():].strip(), f"EPSG:{match.group(1)}"
    return value.strip(), None


def extension(path: str) -> str:
    return os.path.splitext(path.rstrip("/\\"))[1].lower()


def clean_path(value: str) -> str:
    return os.path.expanduser(value.strip().replace("`", ""))
