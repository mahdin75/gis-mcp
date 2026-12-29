import os
import matplotlib.pyplot as plt
import geopandas as gpd
import rasterio
from rasterio.plot import show as rioshow
from shapely import wkt
from typing import List, Dict, Any

from ..mcp import gis_mcp
from ..show_map.inputs import RASTER_EXTENSIONS, clean_path, extension, is_wkt, split_ewkt


@gis_mcp.tool()
def create_map(
    layers: List[Dict[str, Any]],
    filename: str = "map",
    filetype: str = "png",
    title: str = None,
    show_grid: bool = True,
    add_legend: bool = True,
    output_dir: str = "outputs"
) -> Dict[str, Any]:
    """
    Create a styled map from multiple inputs (vectors, rasters, WKT, or coords).

    Args:
        layers: List of dicts, each containing "data" and "style".
            data can be: vector or raster file path, WKT string, coords, or GeoDataFrame
        filename: Output filename (without extension).
        filetype: png, pdf, jpg...
        title: Optional map title.
        show_grid: Draw a grid.
        add_legend: Add legend if labels are provided.
        output_dir: Directory to save output.
    """
    try:
        fig, ax = plt.subplots(figsize=(10, 8))

        for layer in layers:
            data = layer.get("data")
            style = layer.get("style", {})
            label = style.pop("label", None) 

            gdf = None

            if isinstance(data, str):
                if is_wkt(data):
                    text, crs = split_ewkt(data)
                    geom = wkt.loads(text)
                    gdf = gpd.GeoDataFrame(geometry=[geom], crs=crs or "EPSG:4326")
                else:
                    data = os.path.abspath(clean_path(data))
                    if not os.path.exists(data):
                        raise FileNotFoundError(f"File not found: {data}")
                    if extension(data) in RASTER_EXTENSIONS:
                        with rasterio.open(data) as src:
                            rioshow(src, ax=ax, **style)
                            continue
                    gdf = gpd.read_file(data)

            elif isinstance(data, gpd.GeoDataFrame):
                gdf = data

            elif isinstance(data, list):
                from shapely.geometry import Polygon, LineString, Point
                if len(data) > 2:
                    geom = Polygon(data)
                elif len(data) == 2:
                    geom = LineString(data)
                else:
                    geom = Point(data)
                gdf = gpd.GeoDataFrame(geometry=[geom], crs="EPSG:4326")

            if gdf is not None:
                if "column" in style: 
                    column = style.pop("column")
                    gdf.plot(ax=ax, column=column, **style, label=label)
                else:
                    gdf.plot(ax=ax, **style, label=label)

        if title:
            ax.set_title(title, fontsize=14)
        if show_grid:
            ax.grid(True, linestyle="--", alpha=0.5)
        if add_legend:
            handles, labels = ax.get_legend_handles_labels()
            if labels:
                ax.legend()

        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.abspath(os.path.join(output_dir, f"{filename}.{filetype}"))
        plt.savefig(output_path, dpi=300, bbox_inches="tight")
        plt.close(fig)

        return {
            "status": "success",
            "message": f"Map created and saved to {output_path}",
            "output_path": output_path
        }

    except Exception as e:
        return {"status": "error", "message": f"create_map failed: {str(e)}"}
