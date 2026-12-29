"""MCP Apps viewer resource for ``show_map``."""

from __future__ import annotations

import copy
import re
from functools import lru_cache
from pathlib import Path

import mcp.types as mcp_types
from fastmcp.resources.resource import FunctionResource

VIEWER_URI = "ui://gis-mcp/map/v1.html"
VIEWER_MIME_TYPE = "text/html;profile=mcp-app"
BASEMAP_ORIGIN = "https://tile.openstreetmap.org"

VIEWER_META = {
    "ui": {
        "csp": {"resourceDomains": [BASEMAP_ORIGIN]},
        "prefersBorder": True,
    }
}

_HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def viewer_html() -> str:
    """Return the viewer as one self-contained HTML document."""
    template = (_HERE / "viewer.html").read_text(encoding="utf-8")
    css = (_HERE / "vendor" / "leaflet.css").read_text(encoding="utf-8")
    js = (_HERE / "vendor" / "leaflet.js").read_text(encoding="utf-8")
    license_text = (_HERE / "vendor" / "LICENSE-leaflet.txt").read_text(encoding="utf-8")

    # The viewer draws points as circles, so Leaflet's icon images are unused.
    css = re.sub(r"url\((?:images/[^)]*|#default#VML)\)", "none", css)
    js = re.sub(r"//# sourceMappingURL=.*", "", js)
    license_comment = "/*! Leaflet 1.9.4\n" + license_text.replace("*/", "* /") + "\n*/\n"

    return template.replace("/*__LEAFLET_CSS__*/", css).replace(
        "/*__LEAFLET_JS__*/", license_comment + js
    )


class _ViewerResource(FunctionResource):
    # FastMCP only accepts MIME types without parameters, so the MCP Apps
    # MIME type is applied when the resource is serialized.
    def to_mcp_resource(self, *, include_fastmcp_meta=None, **overrides):
        overrides["mimeType"] = VIEWER_MIME_TYPE
        return super().to_mcp_resource(include_fastmcp_meta=include_fastmcp_meta, **overrides)


def _read_viewer() -> str:
    return viewer_html()


def register_viewer(server) -> None:
    server.add_resource(
        _ViewerResource.from_function(
            _read_viewer,
            uri=VIEWER_URI,
            name="map_viewer",
            description="Interactive map viewer used by show_map.",
            mime_type="text/html",
            meta=copy.deepcopy(VIEWER_META),
        )
    )

    # The installed MCP SDK drops resource metadata from resources/read.
    handlers = server._mcp_server.request_handlers
    original = handlers[mcp_types.ReadResourceRequest]

    async def read_resource(request):
        result = await original(request)
        if str(request.params.uri) == VIEWER_URI:
            for item in result.root.contents:
                item.mimeType = VIEWER_MIME_TYPE
                item.meta = copy.deepcopy(VIEWER_META)
        return result

    handlers[mcp_types.ReadResourceRequest] = read_resource
