"""Generate the MyLife OS PNG icons from the app's simple vector geometry."""
from pathlib import Path
import struct
import zlib

ROOT = Path(__file__).resolve().parents[1] / "static"
SHAPE = [(39,140),(39,52),(61,52),(96,105),(131,52),(153,52),(153,140),
         (129,140),(129,91),(96,139),(63,91),(63,140)]

def inside(x, y):
    result = False
    j = len(SHAPE) - 1
    for i, (xi, yi) in enumerate(SHAPE):
        xj, yj = SHAPE[j]
        if (yi > y) != (yj > y) and x < (xj-xi)*(y-yi)/(yj-yi)+xi:
            result = not result
        j = i
    return result

def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data) & 0xffffffff)

def generate(size):
    background, foreground = bytes.fromhex("171e34"), bytes.fromhex("a69aff")
    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            pixels.extend(foreground if inside((x+.5)*192/size, (y+.5)*192/size) else background)
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    content = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")
    (ROOT / f"app-icon-{size}.png").write_bytes(content)

if __name__ == "__main__":
    for size in (180, 192, 512, 1024):
        generate(size)
