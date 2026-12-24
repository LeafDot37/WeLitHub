"""Generate PNG icons for the Windows Share Target AppX package."""

import struct
import zlib
from pathlib import Path


def make_png(width: int, height: int, rgb: tuple[int, int, int]) -> bytes:
    r, g, b = rgb
    row = b"\x00" + bytes([r, g, b, 255]) * width
    raw = row * height

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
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
        (assets / name).write_bytes(make_png(w, h, (37, 99, 235)))


if __name__ == "__main__":
    main()
