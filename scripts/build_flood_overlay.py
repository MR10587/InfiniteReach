"""Create a browser-friendly flood-mask overlay from the existing binary mask.

The source GeoTIFF is never modified. Only a downsampled transparent PNG and a
small bounds document are written into the frontend's generated data folder.
"""

from __future__ import annotations

import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling

ROOT = Path(__file__).resolve().parents[1]
RASTER_PATH = ROOT / "data" / "ortho_blessem_20210718_mask_v.01.24.tif"
OUTPUT_DIR = ROOT / "frontend" / "public" / "data"
PNG_PATH = OUTPUT_DIR / "flood_mask_overlay.png"
BOUNDS_PATH = OUTPUT_DIR / "flood_mask_bounds.json"

MAX_DIMENSION_PX = 2048
FLOOD_RGBA = (56, 189, 248, 122)  # cyan, translucent


def write_png(path: Path, rgba: np.ndarray) -> None:
    """Write an RGBA PNG using only the standard library."""
    height, width, channels = rgba.shape
    if channels != 4 or rgba.dtype != np.uint8:
        raise ValueError("expected an HxWx4 uint8 RGBA array")

    raw = b"".join(b"\x00" + rgba[row].tobytes() for row in range(height))

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, level=9))
        + chunk(b"IEND", b"")
    )


def main() -> int:
    if not RASTER_PATH.is_file():
        print(f"ERROR: raster not found: {RASTER_PATH}", file=sys.stderr)
        return 2

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with rasterio.open(RASTER_PATH) as src:
        scale = min(1.0, MAX_DIMENSION_PX / max(src.width, src.height))
        out_width = max(1, int(round(src.width * scale)))
        out_height = max(1, int(round(src.height * scale)))

        mask = src.read(
            1,
            out_shape=(out_height, out_width),
            resampling=Resampling.nearest,
            masked=True,
        )
        flooded = np.ma.filled(mask == 1, False).astype(bool)

        rgba = np.zeros((out_height, out_width, 4), dtype=np.uint8)
        rgba[flooded] = FLOOD_RGBA
        write_png(PNG_PATH, rgba)

        transformer = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)
        corners = [
            transformer.transform(x, y)
            for x in (src.bounds.left, src.bounds.right)
            for y in (src.bounds.bottom, src.bounds.top)
        ]
        west = min(lon for lon, _ in corners)
        east = max(lon for lon, _ in corners)
        south = min(lat for _, lat in corners)
        north = max(lat for _, lat in corners)

        flooded_pixels = np.argwhere(flooded)
        flooded_bounds = None
        if flooded_pixels.size > 0:
            row_min, col_min = flooded_pixels.min(axis=0)
            row_max, col_max = flooded_pixels.max(axis=0)
            cell_width = (src.bounds.right - src.bounds.left) / out_width
            cell_height = (src.bounds.top - src.bounds.bottom) / out_height
            flood_west_projected = src.bounds.left + int(col_min) * cell_width
            flood_east_projected = src.bounds.left + (int(col_max) + 1) * cell_width
            flood_north_projected = src.bounds.top - int(row_min) * cell_height
            flood_south_projected = src.bounds.top - (int(row_max) + 1) * cell_height
            flood_corners = [
                transformer.transform(x, y)
                for x in (flood_west_projected, flood_east_projected)
                for y in (flood_south_projected, flood_north_projected)
            ]
            flooded_bounds = [
                [min(lon for lon, _ in flood_corners), min(lat for _, lat in flood_corners)],
                [max(lon for lon, _ in flood_corners), max(lat for _, lat in flood_corners)],
            ]

        bounds_document = {
            "crs": "EPSG:4326",
            "bounds": [[west, south], [east, north]],
            "flooded_bounds": flooded_bounds,
            "flooded_pixel_count": int(flooded.sum()),
            "source": str(RASTER_PATH.relative_to(ROOT)).replace("\\", "/"),
            "source_crs": str(src.crs),
            "source_bounds_projected": [
                src.bounds.left,
                src.bounds.bottom,
                src.bounds.right,
                src.bounds.top,
            ],
            "overlay_size_px": [out_width, out_height],
            "resampling": "nearest",
            "flood_class": 1,
            "note": (
                "Derived from the binary historical flood mask. It is a sampled "
                "visual overlay, not a navigation or road-closure product."
            ),
        }

    BOUNDS_PATH.write_text(
        json.dumps(bounds_document, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {PNG_PATH.relative_to(ROOT)} ({out_width}x{out_height})")
    print(f"Wrote {BOUNDS_PATH.relative_to(ROOT)}")
    if flooded_bounds is not None:
        print(f"Flooded extent WGS84: {flooded_bounds}")
    else:
        print("Flooded extent: no flood pixels found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
