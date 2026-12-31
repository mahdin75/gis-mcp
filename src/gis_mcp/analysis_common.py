"""Shared helpers for vector, raster, terrain, and geostatistics tools."""

from __future__ import annotations

import ast
import logging
import math
import operator
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Sequence, Tuple

import numpy as np

from .compact import vector_preview
from .gdf_cache import read_vector
from .storage_config import resolve_path

logger = logging.getLogger(__name__)

MAX_INTERPOLATION_CELLS = 4_000_000
MAX_VIEWSHED_SIDE = 1500


def missing_dependency_error(package: str, extra: str) -> ImportError:
    return ImportError(
        f"{package} is required for this tool. Install it with: pip install gis-mcp[{extra}]"
    )


def require_module(module_name: str, extra: str, package: Optional[str] = None):
    """Import a module or raise an actionable optional-dependency error."""
    try:
        return __import__(module_name)
    except ImportError as exc:
        raise missing_dependency_error(package or module_name, extra) from exc


def resolve_output_path(path: str) -> Path:
    resolved = resolve_path(path, relative_to_storage=True)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def load_vector(path: str):
    gdf = read_vector(path)
    if gdf.crs is None:
        raise ValueError(f"Vector file '{path}' has no CRS. Assign a CRS before analysis.")
    return gdf


def align_crs(left, right, right_path: str = "overlay"):
    if left.crs is None or right.crs is None:
        raise ValueError("Both vector inputs must have a CRS.")
    if left.crs != right.crs:
        right = right.to_crs(left.crs)
    return right


def make_valid_geometries(gdf):
    out = gdf.copy()
    invalid = ~out.geometry.is_valid
    if invalid.any():
        out.loc[invalid, out.geometry.name] = out.loc[invalid].geometry.make_valid()
    empty = out.geometry.is_empty | out.geometry.isna()
    if empty.any():
        out = out.loc[~empty].copy()
    return out


def vector_result(
    gdf,
    *,
    message: str,
    output_path: Optional[str] = None,
    max_features: int = 5,
    offset: int = 0,
    columns: Optional[str] = None,
    include_geometry: bool = True,
    precision: Optional[int] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    saved = None
    if output_path:
        resolved = resolve_output_path(output_path)
        gdf.to_file(str(resolved))
        saved = str(resolved)
    page = vector_preview(
        gdf,
        max_features=max_features,
        offset=offset,
        columns=columns,
        include_geometry=include_geometry,
        precision=precision,
    )
    result = {
        "status": "success",
        "message": message,
        "num_features": int(len(gdf)),
        "crs": str(gdf.crs) if gdf.crs is not None else None,
        "columns": list(gdf.columns),
        "preview": page["preview"],
        "returned": page["returned"],
        "offset": page["offset"],
        "truncated": page["truncated"],
        "output_path": saved,
        "empty": bool(len(gdf) == 0),
    }
    if extra:
        result.update(extra)
    return result


def open_raster(path: str):
    import rasterio

    clean = path.replace("`", "")
    if clean.lower().startswith("https://"):
        return rasterio.open(clean)
    local = Path(clean).expanduser()
    if not local.is_file():
        raise FileNotFoundError(f"Raster not found at '{local}'.")
    return rasterio.open(str(local))


def raster_metadata(src, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    meta = {
        "crs": str(src.crs) if src.crs else None,
        "width": int(src.width),
        "height": int(src.height),
        "count": int(src.count),
        "dtype": str(src.dtypes[0]),
        "nodata": None if src.nodata is None else _json_number(src.nodata),
        "bounds": [float(v) for v in src.bounds],
        "transform": [float(v) for v in src.transform][:6],
        "resolution": [float(src.res[0]), float(src.res[1])],
    }
    if extra:
        meta.update(extra)
    return meta


def _json_number(value: Any) -> Any:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    if math.isnan(number):
        return None
    if number.is_integer():
        return int(number)
    return number


def cell_sizes_meters(src) -> Tuple[float, float]:
    """Return pixel width and height in meters.

    Projected CRS values are treated as meters when the CRS unit is metre.
    Geographic CRS values are converted with a local meters-per-degree estimate
    at the raster center latitude.
    """
    dx = abs(float(src.res[0]))
    dy = abs(float(src.res[1]))
    crs = src.crs
    if crs is None:
        return dx, dy
    try:
        geographic = bool(crs.is_geographic)
    except Exception:
        geographic = False
    if not geographic:
        return dx, dy
    lat = (float(src.bounds.bottom) + float(src.bounds.top)) / 2.0
    meters_per_deg_lat = 111132.92 - 559.82 * math.cos(2 * math.radians(lat))
    meters_per_deg_lon = 111412.84 * math.cos(math.radians(lat)) - 93.5 * math.cos(
        3 * math.radians(lat)
    )
    return dx * abs(meters_per_deg_lon), dy * abs(meters_per_deg_lat)


def read_band_masked(src, band: int = 1) -> np.ma.MaskedArray:
    data = src.read(band, masked=True)
    if src.nodata is not None:
        data = np.ma.masked_equal(data, src.nodata)
    return np.ma.masked_invalid(data.astype("float64"))


def write_raster(
    path: str,
    array: np.ndarray,
    profile: Dict[str, Any],
    *,
    nodata: Optional[float] = None,
) -> str:
    import rasterio

    resolved = resolve_output_path(path)
    data = np.asarray(array)
    if data.ndim == 2:
        data = data[np.newaxis, ...]
    profile = profile.copy()
    profile.update(
        driver="GTiff",
        height=int(data.shape[1]),
        width=int(data.shape[2]),
        count=int(data.shape[0]),
        dtype=str(data.dtype),
    )
    if nodata is not None:
        profile["nodata"] = nodata
    with rasterio.open(str(resolved), "w", **profile) as dst:
        dst.write(data)
    return str(resolved)


def raster_success(path: str, message: str, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    with open_raster(path) as src:
        payload = {
            "status": "success",
            "message": message,
            "output_path": path,
            "metadata": raster_metadata(src),
        }
    if extra:
        payload.update(extra)
    return payload


def parse_bounds(bounds: Optional[Sequence[float]], fallback) -> Tuple[float, float, float, float]:
    if bounds is None:
        minx, miny, maxx, maxy = [float(v) for v in fallback]
    else:
        if len(bounds) != 4:
            raise ValueError("bounds must be [minx, miny, maxx, maxy].")
        minx, miny, maxx, maxy = [float(v) for v in bounds]
    if not (maxx > minx and maxy > miny):
        raise ValueError("bounds must have maxx > minx and maxy > miny.")
    return minx, miny, maxx, maxy


def interpolation_grid(
    bounds: Tuple[float, float, float, float],
    resolution: Optional[float],
    width: Optional[int],
    height: Optional[int],
) -> Tuple[np.ndarray, np.ndarray, Any, int, int, float, float]:
    from rasterio.transform import from_origin

    minx, miny, maxx, maxy = bounds
    span_x = maxx - minx
    span_y = maxy - miny
    if resolution is not None:
        if resolution <= 0:
            raise ValueError("resolution must be positive.")
        cols = max(1, int(math.ceil(span_x / resolution)))
        rows = max(1, int(math.ceil(span_y / resolution)))
        dx = span_x / cols
        dy = span_y / rows
    else:
        cols = int(width or 100)
        rows = int(height or 100)
        if cols < 1 or rows < 1:
            raise ValueError("width and height must be positive integers.")
        dx = span_x / cols
        dy = span_y / rows
    cells = cols * rows
    if cells > MAX_INTERPOLATION_CELLS:
        raise ValueError(
            f"Interpolation grid has {cells} cells, which exceeds the limit of "
            f"{MAX_INTERPOLATION_CELLS}. Increase resolution or reduce width/height."
        )
    transform = from_origin(minx, maxy, dx, dy)
    xs = minx + (np.arange(cols) + 0.5) * dx
    ys = maxy - (np.arange(rows) + 0.5) * dy
    grid_x, grid_y = np.meshgrid(xs, ys)
    return grid_x, grid_y, transform, cols, rows, dx, dy


def point_samples(gdf, value_field: str) -> Tuple[np.ndarray, np.ndarray, Any]:
    if value_field not in gdf.columns:
        raise ValueError(f"Value field '{value_field}' was not found.")
    geom_types = set(gdf.geometry.geom_type.unique())
    if not geom_types.issubset({"Point", "MultiPoint"}):
        raise ValueError("Interpolation requires point geometries.")
    exploded = gdf.explode(index_parts=False, ignore_index=True)
    values = exploded[value_field].astype(float)
    valid = exploded.geometry.notna() & ~exploded.geometry.is_empty & values.notna()
    exploded = exploded.loc[valid]
    values = values.loc[valid]
    if len(exploded) < 1:
        raise ValueError("No valid point samples with numeric values were found.")
    xy = np.column_stack([exploded.geometry.x.to_numpy(), exploded.geometry.y.to_numpy()])
    return xy, values.to_numpy(dtype="float64"), exploded.crs


def distance_coordinates(xy: np.ndarray, crs) -> Tuple[np.ndarray, str]:
    """Return coordinates suitable for Euclidean distance.

    Geographic CRS samples are converted to a local equirectangular meter
    system so IDW, spline, variogram, and kriging distances are not computed
    in degrees.
    """
    geographic = False
    if crs is not None:
        try:
            geographic = bool(crs.is_geographic)
        except Exception:
            geographic = False
    if not geographic:
        return xy, "crs"
    lon0 = float(np.mean(xy[:, 0]))
    lat0 = float(np.mean(xy[:, 1]))
    meters_per_deg_lat = 111132.92 - 559.82 * math.cos(2 * math.radians(lat0))
    meters_per_deg_lon = 111412.84 * math.cos(math.radians(lat0))
    projected = np.column_stack(
        [
            (xy[:, 0] - lon0) * meters_per_deg_lon,
            (xy[:, 1] - lat0) * meters_per_deg_lat,
        ]
    )
    return projected, "meters"


def project_grid(grid_x: np.ndarray, grid_y: np.ndarray, crs, sample_xy: np.ndarray) -> np.ndarray:
    geographic = False
    if crs is not None:
        try:
            geographic = bool(crs.is_geographic)
        except Exception:
            geographic = False
    if not geographic:
        return np.column_stack([grid_x.ravel(), grid_y.ravel()])
    lon0 = float(np.mean(sample_xy[:, 0]))
    lat0 = float(np.mean(sample_xy[:, 1]))
    meters_per_deg_lat = 111132.92 - 559.82 * math.cos(2 * math.radians(lat0))
    meters_per_deg_lon = 111412.84 * math.cos(math.radians(lat0))
    return np.column_stack(
        [
            (grid_x.ravel() - lon0) * meters_per_deg_lon,
            (grid_y.ravel() - lat0) * meters_per_deg_lat,
        ]
    )


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_COMPARE_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}
_FUNCTIONS = {
    "abs": np.abs,
    "sqrt": np.sqrt,
    "log": np.log,
    "log10": np.log10,
    "exp": np.exp,
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "minimum": np.minimum,
    "maximum": np.maximum,
    "where": np.where,
}


def safe_eval_raster(expression: str, names: Dict[str, Any]) -> np.ndarray:
    """Evaluate a restricted raster expression against named arrays."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid raster expression: {exc}") from exc
    return _eval_node(tree.body, names)


def _eval_node(node: ast.AST, names: Dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise ValueError(f"Unknown name '{node.id}' in raster expression.")
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand, names))
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](
            _eval_node(node.left, names), _eval_node(node.right, names)
        )
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
        op = type(node.ops[0])
        if op not in _COMPARE_OPS:
            raise ValueError("Unsupported comparison in raster expression.")
        return _COMPARE_OPS[op](
            _eval_node(node.left, names), _eval_node(node.comparators[0], names)
        )
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        func = _FUNCTIONS.get(node.func.id)
        if func is None:
            raise ValueError(f"Unsupported function '{node.func.id}' in raster expression.")
        if node.keywords:
            raise ValueError("Keyword arguments are not supported in raster expressions.")
        args = [_eval_node(arg, names) for arg in node.args]
        return func(*args)
    raise ValueError("Raster expression contains unsupported syntax.")


def parse_reclass_map(reclass_map: Dict[Any, Any]) -> Tuple[Dict[float, Any], list]:
    import re

    exact: Dict[float, Any] = {}
    ranges = []
    range_re = re.compile(
        r"^\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*-\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*$"
    )
    for key, new_value in reclass_map.items():
        text = str(key).strip()
        matched = range_re.match(text)
        if matched:
            start = float(matched.group(1))
            end = float(matched.group(2))
            if end < start:
                raise ValueError(f"Reclass range '{text}' has end < start.")
            ranges.append((start, end, new_value))
            continue
        exact[float(key)] = new_value
    return exact, ranges
