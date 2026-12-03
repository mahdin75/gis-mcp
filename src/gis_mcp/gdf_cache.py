"""Small mtime-keyed cache for repeated vector reads in one server process."""

from __future__ import annotations

import os
from collections import OrderedDict
from typing import Any, List, Optional

_CACHE: "OrderedDict[tuple, Any]" = OrderedDict()
_MAX_ENTRIES = 16


def clear_cache() -> None:
    _CACHE.clear()


def list_vector_layers(path: str) -> List[str]:
    """Return layer names for a vector dataset, or [] if listing is unsupported."""
    try:
        import pyogrio

        return [str(row[0]) for row in pyogrio.list_layers(path)]
    except Exception:
        pass
    try:
        import fiona

        return [str(name) for name in fiona.listlayers(path)]
    except Exception:
        return []


def read_vector(path: str, layer: Optional[str] = None) -> Any:
    """Read a vector file, reusing the previous GeoDataFrame when the file is unchanged."""
    import geopandas as gpd

    stat = os.stat(path)
    key = (os.path.abspath(path), layer, stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(key)
    if cached is not None:
        _CACHE.move_to_end(key)
        return cached.copy()

    gdf = gpd.read_file(path) if layer is None else gpd.read_file(path, layer=layer)
    _CACHE[key] = gdf
    while len(_CACHE) > _MAX_ENTRIES:
        _CACHE.popitem(last=False)
    return gdf.copy()
