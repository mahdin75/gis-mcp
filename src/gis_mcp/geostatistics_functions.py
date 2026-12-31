"""Interpolation and geostatistics tools."""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from .analysis_common import (
    distance_coordinates,
    interpolation_grid,
    load_vector,
    parse_bounds,
    point_samples,
    project_grid,
    raster_success,
    require_module,
    write_raster,
)
from .mcp import gis_mcp

logger = logging.getLogger(__name__)

GEOSTATS_EXTRA = "geostatistics"


@gis_mcp.resource("gis://geostatistics/operations")
def get_geostatistics_operations() -> Dict[str, List[str]]:
    """List interpolation and geostatistics operations."""
    return {
        "operations": [
            "interpolate_idw",
            "interpolate_spline",
            "interpolate_kriging",
            "variogram_analysis",
        ]
    }


def _prepare_interpolation(
    points_path: str,
    value_field: str,
    resolution: Optional[float],
    width: Optional[int],
    height: Optional[int],
    bounds: Optional[Sequence[float]],
):
    gdf = load_vector(points_path)
    xy, values, crs = point_samples(gdf, value_field)
    extent = parse_bounds(bounds, gdf.total_bounds)
    grid_x, grid_y, transform, cols, rows, dx, dy = interpolation_grid(
        extent, resolution, width, height
    )
    sample_xy, distance_units = distance_coordinates(xy, crs)
    grid_xy = project_grid(grid_x, grid_y, crs, xy)
    return {
        "gdf": gdf,
        "xy": xy,
        "values": values,
        "crs": crs,
        "extent": extent,
        "grid_x": grid_x,
        "grid_y": grid_y,
        "transform": transform,
        "cols": cols,
        "rows": rows,
        "dx": dx,
        "dy": dy,
        "sample_xy": sample_xy,
        "grid_xy": grid_xy,
        "distance_units": distance_units,
    }


def _save_interpolation(output_path: str, grid: np.ndarray, prepared: dict, nodata: float) -> str:
    profile = {
        "driver": "GTiff",
        "height": prepared["rows"],
        "width": prepared["cols"],
        "count": 1,
        "dtype": "float32",
        "crs": prepared["crs"],
        "transform": prepared["transform"],
        "nodata": nodata,
    }
    data = np.where(np.isfinite(grid), grid, nodata).astype("float32")
    return write_raster(output_path, data, profile, nodata=nodata)


def _idw_predict(sample_xy, values, grid_xy, power: float, neighborhood: Optional[int], radius: Optional[float]):
    from scipy.spatial import cKDTree

    if power <= 0:
        raise ValueError("power must be positive.")
    tree = cKDTree(sample_xy)
    k = int(neighborhood) if neighborhood else min(12, len(values))
    k = max(1, min(k, len(values)))
    distances, indexes = tree.query(grid_xy, k=k, distance_upper_bound=radius if radius else np.inf)
    if k == 1:
        distances = distances[:, None]
        indexes = indexes[:, None]
    predictions = np.full(grid_xy.shape[0], np.nan, dtype="float64")
    for i in range(grid_xy.shape[0]):
        dist = distances[i]
        idx = indexes[i]
        valid = np.isfinite(dist) & (idx < len(values))
        if not np.any(valid):
            continue
        dist = dist[valid]
        idx = idx[valid]
        zero = dist == 0
        if np.any(zero):
            predictions[i] = float(values[idx[zero][0]])
            continue
        weights = 1.0 / np.power(dist, power)
        predictions[i] = float(np.sum(weights * values[idx]) / np.sum(weights))
    return predictions


@gis_mcp.tool()
def interpolate_idw(
    points_path: str,
    value_field: str,
    output_path: str,
    power: float = 2.0,
    neighborhood: Optional[int] = 12,
    radius: Optional[float] = None,
    resolution: Optional[float] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    bounds: Optional[List[float]] = None,
    nodata: float = -9999.0,
) -> Dict[str, Any]:
    """Interpolate point values with Inverse Distance Weighting and save a raster."""
    try:
        require_module("scipy", GEOSTATS_EXTRA)
        prepared = _prepare_interpolation(
            points_path, value_field, resolution, width, height, bounds
        )
        predicted = _idw_predict(
            prepared["sample_xy"],
            prepared["values"],
            prepared["grid_xy"],
            power,
            neighborhood,
            radius,
        )
        grid = predicted.reshape(prepared["rows"], prepared["cols"])
        saved = _save_interpolation(output_path, grid, prepared, nodata)
        finite = grid[np.isfinite(grid)]
        return raster_success(
            saved,
            "IDW interpolation completed successfully.",
            extra={
                "method": "idw",
                "value_field": value_field,
                "power": power,
                "neighborhood": neighborhood,
                "radius": radius,
                "samples": int(len(prepared["values"])),
                "distance_units": prepared["distance_units"],
                "min": None if finite.size == 0 else float(np.min(finite)),
                "max": None if finite.size == 0 else float(np.max(finite)),
            },
        )
    except Exception as exc:
        logger.error("Error in interpolate_idw: %s", exc)
        return {"status": "error", "message": str(exc)}


@gis_mcp.tool()
def interpolate_spline(
    points_path: str,
    value_field: str,
    output_path: str,
    kernel: str = "thin_plate_spline",
    smoothing: float = 0.0,
    neighbors: Optional[int] = None,
    resolution: Optional[float] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    bounds: Optional[List[float]] = None,
    nodata: float = -9999.0,
) -> Dict[str, Any]:
    """Interpolate point values with a radial basis spline and save a raster."""
    try:
        require_module("scipy", GEOSTATS_EXTRA)
        from scipy.interpolate import RBFInterpolator

        prepared = _prepare_interpolation(
            points_path, value_field, resolution, width, height, bounds
        )
        if len(prepared["values"]) < 3:
            raise ValueError("Spline interpolation requires at least 3 sample points.")
        interpolator = RBFInterpolator(
            prepared["sample_xy"],
            prepared["values"],
            kernel=kernel,
            smoothing=float(smoothing),
            neighbors=neighbors,
        )
        predicted = interpolator(prepared["grid_xy"])
        grid = np.asarray(predicted, dtype="float64").reshape(prepared["rows"], prepared["cols"])
        saved = _save_interpolation(output_path, grid, prepared, nodata)
        finite = grid[np.isfinite(grid)]
        return raster_success(
            saved,
            "Spline interpolation completed successfully.",
            extra={
                "method": "spline",
                "kernel": kernel,
                "smoothing": smoothing,
                "samples": int(len(prepared["values"])),
                "distance_units": prepared["distance_units"],
                "min": None if finite.size == 0 else float(np.min(finite)),
                "max": None if finite.size == 0 else float(np.max(finite)),
            },
        )
    except Exception as exc:
        logger.error("Error in interpolate_spline: %s", exc)
        return {"status": "error", "message": str(exc)}


def _empirical_variogram(sample_xy, values, n_lags: int, max_distance: Optional[float]):
    from scipy.spatial.distance import pdist, squareform

    if len(values) < 3:
        raise ValueError("Variogram analysis requires at least 3 sample points.")
    distances = squareform(pdist(sample_xy))
    diffs = values[:, None] - values[None, :]
    iu = np.triu_indices(len(values), k=1)
    dist = distances[iu]
    gamma = 0.5 * diffs[iu] ** 2
    if max_distance is None:
        max_distance = float(np.max(dist)) if dist.size else 1.0
    max_distance = max(float(max_distance), 1e-12)
    n_lags = max(3, min(int(n_lags), max(3, len(values) - 1)))
    bins = np.linspace(0.0, max_distance, n_lags + 1)
    lag_centers = []
    lag_gamma = []
    lag_counts = []
    for i in range(n_lags):
        mask = (dist >= bins[i]) & (dist < bins[i + 1] if i < n_lags - 1 else dist <= bins[i + 1])
        count = int(np.count_nonzero(mask))
        lag_counts.append(count)
        lag_centers.append(float(0.5 * (bins[i] + bins[i + 1])))
        lag_gamma.append(None if count == 0 else float(np.mean(gamma[mask])))
    return {
        "max_distance": max_distance,
        "lags": lag_centers,
        "gamma": lag_gamma,
        "counts": lag_counts,
    }


def _pairwise_variogram(sample_xy, values):
    from scipy.spatial.distance import pdist, squareform

    distances = squareform(pdist(sample_xy))
    diffs = values[:, None] - values[None, :]
    iu = np.triu_indices(len(values), k=1)
    dist = distances[iu]
    gamma = 0.5 * diffs[iu] ** 2
    order = np.argsort(dist)
    return {
        "max_distance": float(np.max(dist)) if dist.size else 1.0,
        "lags": [float(v) for v in dist[order]],
        "gamma": [float(v) for v in gamma[order]],
        "counts": [1] * int(dist.size),
        "binned": False,
    }


def _fit_variogram(lags, gamma, model: str):
    from scipy.optimize import curve_fit

    x = np.array([lag for lag, g in zip(lags, gamma) if g is not None], dtype="float64")
    y = np.array([g for g in gamma if g is not None], dtype="float64")
    if x.size < 3:
        raise ValueError("Not enough populated lag bins to fit a variogram model.")

    def spherical(h, nugget, sill, range_):
        h = np.asarray(h, dtype="float64")
        out = np.empty_like(h)
        inside = h <= range_
        hr = np.divide(h, range_, out=np.zeros_like(h), where=range_ != 0)
        out[inside] = nugget + sill * (1.5 * hr[inside] - 0.5 * hr[inside] ** 3)
        out[~inside] = nugget + sill
        out[h == 0] = 0.0
        return out

    def exponential(h, nugget, sill, range_):
        h = np.asarray(h, dtype="float64")
        out = nugget + sill * (1.0 - np.exp(-h / np.maximum(range_, 1e-12)))
        out = np.where(h == 0, 0.0, out)
        return out

    def gaussian(h, nugget, sill, range_):
        h = np.asarray(h, dtype="float64")
        out = nugget + sill * (1.0 - np.exp(-(h ** 2) / np.maximum(range_, 1e-12) ** 2))
        out = np.where(h == 0, 0.0, out)
        return out

    models = {"spherical": spherical, "exponential": exponential, "gaussian": gaussian}
    if model not in models:
        raise ValueError("model must be spherical, exponential, or gaussian.")
    nugget0 = max(0.0, float(np.min(y)))
    sill0 = max(float(np.max(y) - nugget0), 1e-6)
    range0 = max(float(np.max(x) / 2.0), 1e-6)
    popt, _ = curve_fit(
        models[model],
        x,
        y,
        p0=[nugget0, sill0, range0],
        bounds=([0.0, 0.0, 1e-12], [np.inf, np.inf, np.inf]),
        maxfev=10000,
    )
    fitted = models[model](x, *popt)
    rmse = float(np.sqrt(np.mean((fitted - y) ** 2)))
    return {
        "model": model,
        "nugget": float(popt[0]),
        "partial_sill": float(popt[1]),
        "sill": float(popt[0] + popt[1]),
        "range": float(popt[2]),
        "rmse": rmse,
    }


@gis_mcp.tool()
def variogram_analysis(
    points_path: str,
    value_field: str,
    model: str = "spherical",
    n_lags: int = 12,
    max_distance: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute an empirical variogram from point samples and fit a model."""
    try:
        require_module("scipy", GEOSTATS_EXTRA)
        gdf = load_vector(points_path)
        xy, values, crs = point_samples(gdf, value_field)
        sample_xy, distance_units = distance_coordinates(xy, crs)
        empirical = _empirical_variogram(sample_xy, values, int(n_lags), max_distance)
        populated = sum(g is not None for g in empirical["gamma"])
        if populated < 3:
            empirical = _pairwise_variogram(sample_xy, values)
        fitted = _fit_variogram(empirical["lags"], empirical["gamma"], model)
        return {
            "status": "success",
            "message": "Variogram analysis completed successfully.",
            "value_field": value_field,
            "samples": int(len(values)),
            "crs": str(crs),
            "distance_units": distance_units,
            "empirical": empirical,
            "fitted": fitted,
        }
    except Exception as exc:
        logger.error("Error in variogram_analysis: %s", exc)
        return {"status": "error", "message": str(exc)}


@gis_mcp.tool()
def interpolate_kriging(
    points_path: str,
    value_field: str,
    output_path: str,
    method: str = "ordinary",
    variogram_model: str = "spherical",
    resolution: Optional[float] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    bounds: Optional[List[float]] = None,
    nodata: float = -9999.0,
    drift: str = "regional_linear",
    nlags: int = 6,
) -> Dict[str, Any]:
    """Interpolate points with Ordinary or Universal Kriging and save a raster plus variance."""
    try:
        require_module("pykrige", GEOSTATS_EXTRA, package="pykrige")
        from pykrige.ok import OrdinaryKriging
        from pykrige.uk import UniversalKriging

        method = method.lower()
        if method not in {"ordinary", "universal"}:
            raise ValueError("method must be 'ordinary' or 'universal'.")
        prepared = _prepare_interpolation(
            points_path, value_field, resolution, width, height, bounds
        )
        if len(prepared["values"]) < 3:
            raise ValueError("Kriging requires at least 3 sample points.")
        x = prepared["sample_xy"][:, 0]
        y = prepared["sample_xy"][:, 1]
        grid_x = prepared["grid_xy"][:, 0]
        grid_y = prepared["grid_xy"][:, 1]
        if method == "ordinary":
            model = OrdinaryKriging(
                x,
                y,
                prepared["values"],
                variogram_model=variogram_model,
                nlags=nlags,
                verbose=False,
                enable_plotting=False,
            )
        else:
            model = UniversalKriging(
                x,
                y,
                prepared["values"],
                variogram_model=variogram_model,
                drift_terms=[drift] if drift else ["regional_linear"],
                nlags=nlags,
                verbose=False,
                enable_plotting=False,
            )
        z, variance = model.execute("points", grid_x, grid_y)
        grid = np.asarray(z, dtype="float64").reshape(prepared["rows"], prepared["cols"])
        var_grid = np.asarray(variance, dtype="float64").reshape(prepared["rows"], prepared["cols"])
        saved = _save_interpolation(output_path, grid, prepared, nodata)
        variance_path = None
        if output_path.lower().endswith((".tif", ".tiff")):
            variance_path = output_path.rsplit(".", 1)[0] + "_variance.tif"
        else:
            variance_path = output_path + "_variance.tif"
        saved_variance = _save_interpolation(variance_path, var_grid, prepared, nodata)
        finite = grid[np.isfinite(grid)]
        return raster_success(
            saved,
            f"{method.title()} kriging completed successfully.",
            extra={
                "method": method,
                "variogram_model": variogram_model,
                "samples": int(len(prepared["values"])),
                "distance_units": prepared["distance_units"],
                "variance_path": saved_variance,
                "min": None if finite.size == 0 else float(np.min(finite)),
                "max": None if finite.size == 0 else float(np.max(finite)),
            },
        )
    except Exception as exc:
        logger.error("Error in interpolate_kriging: %s", exc)
        return {"status": "error", "message": str(exc)}
