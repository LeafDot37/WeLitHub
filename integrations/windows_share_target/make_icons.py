"""Generate anti-aliased PNG icons matching welithub/static/logo.svg for Windows Share Target."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

BG = (24, 34, 48, 255)          # #182230
PAGE_LEFT = (226, 232, 240, 255)  # #E2E8F0
PAGE_RIGHT = (148, 163, 184, 255) # #94A3B8
ACCENT = (96, 165, 250, 255)      # #60A5FA


def _dist_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _in_round_rect(x: float, y: float, x0: float, y0: float, x1: float, y1: float, r: float) -> bool:
    if x < x0 or x > x1 or y < y0 or y > y1:
        return False
    cx = max(x0 + r, min(x, x1 - r))
    cy = max(y0 + r, min(y, y1 - r))
    if (x < x0 + r or x > x1 - r) and (y < y0 + r or y > y1 - r):
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r
    return True


def _sample_logo(u: float, v: float) -> tuple[int, int, int, int]:
    """Sample logo.svg in normalized 36x36 viewBox coordinates."""
    if not _in_round_rect(u, v, 0.0, 0.0, 36.0, 36.0, 8.5):
        return (0, 0, 0, 0)

    # Accent dot at (22.5, 22.0), r = 1.4
    if math.hypot(u - 22.5, v - 22.0) <= 1.45:
        return ACCENT

    # Accent chevron: (20, 14.5) -> (22.5, 17) -> (20, 19.5), stroke 1.7
    if min(_dist_seg(u, v, 20.0, 14.5, 22.5, 17.0), _dist_seg(u, v, 22.5, 17.0, 20.0, 19.5)) <= 0.88:
        return ACCENT

    # Left page horizontal lines: (13, 13.5)-(15.5, 13.5) and (13, 17)-(15.5, 17)
    if min(_dist_seg(u, v, 13.0, 13.5, 15.5, 13.5), _dist_seg(u, v, 13.0, 17.0, 15.5, 17.0)) <= 0.78:
        return PAGE_LEFT

    # Left page outline: (10.5..17.5, 9..26.5) with rounded left corners
    if _in_round_rect(u, v, 9.7, 8.2, 18.3, 27.3, 1.8) and not _in_round_rect(u, v, 11.3, 9.8, 16.7, 25.7, 0.6):
        if u <= 18.3:
            return PAGE_LEFT

    # Right page outline: (17.5..25.5, 9..26.5) with rounded right corners
    if _in_round_rect(u, v, 16.7, 8.2, 26.3, 27.3, 1.8) and not _in_round_rect(u, v, 18.3, 9.8, 24.7, 25.7, 0.6):
        if u >= 17.5:
            return PAGE_RIGHT

    return BG


def render_logo_png(width: int, height: int, ss: int = 4) -> bytes:
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            r_acc = g_acc = b_acc = a_acc = 0
            for sy in range(ss):
                for sx in range(ss):
                    u = ((x + (sx + 0.5) / ss) / width) * 36.0
                    v = ((y + (sy + 0.5) / ss) / height) * 36.0
                    r, g, b, a = _sample_logo(u, v)
                    r_acc += r * a
                    g_acc += g * a
                    b_acc += b * a
                    a_acc += a
            n = ss * ss
            if a_acc == 0:
                rows.extend((0, 0, 0, 0))
            else:
                rows.extend((r_acc // a_acc, g_acc // a_acc, b_acc // a_acc, a_acc // n))

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + chunk(b"IEND", b"")
    )


def main() -> None:
    assets = Path(__file__).resolve().parent / "app" / "Assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name, (w, h) in {
        "StoreLogo.png": (50, 50),
        "Square44x44Logo.png": (44, 44),
        "Square150x150Logo.png": (150, 150),
    }.items():
        (assets / name).write_bytes(render_logo_png(w, h))


if __name__ == "__main__":
    main()
