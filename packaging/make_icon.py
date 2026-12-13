"""Draws the app icon (the window's logo: three white keys, two black ones on a blue tile) as icon.ico.

Pure Python (zlib + struct), so the build needs no image library. Every size is rendered from the
same 40x40 design with 4x4 supersampling and stored as a PNG inside the .ico.
usage: python make_icon.py <output.ico>
"""

from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

BLUE, WHITE, BLACK = (47, 111, 222), (255, 255, 255), (29, 29, 31)
# (x, y, width, height, corner radius, colour) in a 40x40 design, drawn back to front
SHAPES = [
    (2, 2, 36, 36, 9, BLUE),
    (10, 10, 6, 20, 1.5, WHITE),
    (17, 10, 6, 20, 1.5, WHITE),
    (24, 10, 6, 20, 1.5, WHITE),
    (14, 10, 4, 12, 1, BLACK),
    (22, 10, 4, 12, 1, BLACK),
]
SIZES = (16, 24, 32, 48, 64, 128, 256)
SAMPLES = 4


def inside(px: float, py: float, x: float, y: float, w: float, h: float, r: float) -> bool:
    if not (x <= px <= x + w and y <= py <= y + h):
        return False
    cx = min(max(px, x + r), x + w - r)
    cy = min(max(py, y + r), y + h - r)
    return (px - cx) ** 2 + (py - cy) ** 2 <= r * r


def render(size: int) -> bytes:
    scale = 40 / size
    rows = bytearray()
    for row in range(size):
        rows.append(0)  # PNG filter: none
        for col in range(size):
            red = green = blue = alpha = 0
            for sy in range(SAMPLES):
                for sx in range(SAMPLES):
                    px = (col + (sx + 0.5) / SAMPLES) * scale
                    py = (row + (sy + 0.5) / SAMPLES) * scale
                    colour = None
                    for x, y, w, h, r, fill in SHAPES:
                        if inside(px, py, x, y, w, h, r):
                            colour = fill
                    if colour is not None:
                        red, green, blue, alpha = red + colour[0], green + colour[1], blue + colour[2], alpha + 1
            if alpha:
                rows += bytes((red // alpha, green // alpha, blue // alpha, 255 * alpha // SAMPLES**2))
            else:
                rows += b"\0\0\0\0"
    return png(size, bytes(rows))


def png(size: int, raw: bytes) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def icon(path: Path) -> None:
    images = [render(size) for size in SIZES]
    offset = 6 + 16 * len(images)
    entries = b""
    for size, image in zip(SIZES, images, strict=True):
        side = 0 if size == 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    path.write_bytes(struct.pack("<HHH", 0, 1, len(images)) + entries + b"".join(images))


if __name__ == "__main__":
    icon(Path(sys.argv[1]))
